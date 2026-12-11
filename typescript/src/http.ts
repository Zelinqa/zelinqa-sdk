/**
 * Shared request executor of the Zelinqa V1 SDK.
 *
 * Zero runtime dependency: the global `fetch` is used unless the caller injects
 * one. The executor owns the cross-cutting concerns both clients need — headers,
 * idempotency keys, retries, per-attempt timeouts and error mapping — so that
 * `runtime.ts` and `configuration.ts` only describe routes.
 *
 * The API key is written to exactly one place, the `Authorization` header. It is
 * never logged, never copied into an error and never returned by any accessor.
 */
import {
  apiErrorFromResponse,
  requestIdFromHeaders,
  ZelinqaAPIError,
  ZelinqaConnectionError,
} from "./errors.js";
import type { Fetch, RequestOptions, ZelinqaClientOptions } from "./types.js";
import { VERSION } from "./version.js";

export const DEFAULT_BASE_URL = "https://api.zelinqa.ai";
export const DEFAULT_TIMEOUT_MS = 30_000;
export const DEFAULT_MAX_RETRIES = 2;
/** Environment variable read when `apiKey` is omitted. */
export const API_KEY_ENV = "ZELINQA_API_KEY";
/** Read before `ZELINQA_API_KEY` by the configuration client, as in Python. */
export const CONFIGURATION_API_KEY_ENV = "ZELINQA_CONFIGURATION_API_KEY";
export const USER_AGENT = `zelinqa-typescript/${VERSION}`;

const RETRIABLE_STATUS_CODES: ReadonlySet<number> = new Set([429, 500, 502, 503, 504]);
const BACKOFF_BASE_MS = 500;
const BACKOFF_CAP_MS = 10_000;
const BACKOFF_JITTER_RATIO = 0.25;
const RETRY_AFTER_CAP_MS = 30_000;
const MIN_IDEMPOTENCY_KEY_CHARS = 8;
const MAX_IDEMPOTENCY_KEY_CHARS = 128;
const MAX_PATH_SEGMENT_CHARS = 128;

const TIMEOUT_REASON = Symbol("zelinqa.attempt.timeout");

export type QueryValue = string | number | boolean | undefined;
export type QueryParams = Readonly<Record<string, QueryValue>>;

export interface HttpRequest {
  readonly method: "GET" | "POST";
  /** Absolute route path, starting with `/`. */
  readonly path: string;
  readonly query?: QueryParams | undefined;
  /** JSON body. Omit for `GET`; `POST` routes always send a body. */
  readonly body?: unknown;
  /** True when the route is a mutation and must carry `Idempotency-Key`. */
  readonly mutation?: boolean;
  /** `Accept` header. Defaults to `application/json`. */
  readonly accept?: string;
  readonly options?: RequestOptions | undefined;
}

/** Milliseconds to wait before retrying attempt `attempt` (0-based). */
export function backoffMs(attempt: number, retryAfterSeconds?: number | undefined): number {
  if (retryAfterSeconds !== undefined && Number.isFinite(retryAfterSeconds)) {
    return Math.min(Math.max(retryAfterSeconds, 0) * 1000, RETRY_AFTER_CAP_MS);
  }
  const base = Math.min(BACKOFF_BASE_MS * 2 ** attempt, BACKOFF_CAP_MS);
  return Math.min(base + Math.random() * base * BACKOFF_JITTER_RATIO, BACKOFF_CAP_MS);
}

/**
 * A non-blank environment variable, or `undefined`. Never throws: a runtime
 * without `process`, or one that refuses access to the environment, reads as
 * unset.
 */
function readEnv(name: string): string | undefined {
  try {
    const runtime = globalThis as { process?: { env?: Record<string, string | undefined> } };
    const value = runtime.process?.env?.[name];
    return typeof value === "string" && value.trim() !== "" ? value : undefined;
  } catch {
    return undefined;
  }
}

/** Thrown when a client is built in a browser without `dangerouslyAllowBrowser`. */
const BROWSER_REFUSED_MESSAGE =
  "The Zelinqa SDK refuses to run in a browser: every visitor could read your API key " +
  "in the page. Call Zelinqa from your backend instead, or pass " +
  "dangerouslyAllowBrowser: true if you accept that the key is exposed.";

/** True where both `window` and `document` exist, as in a browser page. */
function runsInBrowser(): boolean {
  const runtime = globalThis as { window?: unknown; document?: unknown };
  return typeof runtime.window !== "undefined" && typeof runtime.document !== "undefined";
}

/** The first of `names` set to a non-blank value, or `undefined`. */
function readFirstEnv(names: readonly string[]): string | undefined {
  for (const name of names) {
    const value = readEnv(name);
    if (value !== undefined) {
      return value;
    }
  }
  return undefined;
}

function validateBaseUrl(rawBaseUrl: string): string {
  let parsed: URL;
  try {
    parsed = new URL(rawBaseUrl);
  } catch {
    throw new TypeError("baseUrl must be an absolute HTTP(S) URL");
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    throw new TypeError("baseUrl must be an absolute HTTP(S) URL");
  }
  if (parsed.username || parsed.password) {
    throw new TypeError("baseUrl must not contain credentials");
  }
  if (parsed.search || parsed.hash) {
    throw new TypeError("baseUrl must not contain a query string or fragment");
  }
  return parsed.toString().replace(/\/$/, "");
}

/** Validates an opaque identifier used in a path and percent-encodes it. */
export function encodePathSegment(value: string, name: string): string {
  if (typeof value !== "string" || value.trim() === "") {
    throw new TypeError(`${name} must not be empty`);
  }
  if (value.length > MAX_PATH_SEGMENT_CHARS) {
    throw new TypeError(`${name} must not exceed ${MAX_PATH_SEGMENT_CHARS} characters`);
  }
  return encodeURIComponent(value);
}

function resolveIdempotencyKey(provided: string | undefined): string {
  if (provided === undefined) {
    return globalThis.crypto.randomUUID();
  }
  if (provided.trim() === "") {
    throw new TypeError("idempotencyKey must not be empty");
  }
  if (provided.length < MIN_IDEMPOTENCY_KEY_CHARS || provided.length > MAX_IDEMPOTENCY_KEY_CHARS) {
    throw new TypeError(
      `idempotencyKey must be between ${MIN_IDEMPOTENCY_KEY_CHARS} and ${MAX_IDEMPOTENCY_KEY_CHARS} characters`,
    );
  }
  return provided;
}

function buildQueryString(query: QueryParams | undefined): string {
  if (query === undefined) {
    return "";
  }
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined) {
      continue;
    }
    search.set(key, typeof value === "string" ? value : String(value));
  }
  const serialized = search.toString();
  return serialized === "" ? "" : `?${serialized}`;
}

/**
 * The body of a response, read within its attempt. `error` is set when reading
 * failed for a reason other than the timeout or an abort, which end the attempt.
 */
type ResponseBody = { readonly text: string } | { readonly error: unknown };

interface Received {
  readonly response: Response;
  readonly body: ResponseBody;
}

/** `response.text()`, rejected with the signal's reason as soon as it aborts. */
function textUntilAborted(response: Response, signal: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(signal.reason);
      return;
    }
    const onAbort = (): void => {
      reject(signal.reason);
    };
    signal.addEventListener("abort", onAbort, { once: true });
    response
      .text()
      .then(resolve, reject)
      .finally(() => signal.removeEventListener("abort", onAbort));
  });
}

/**
 * Reads the whole body while `signal` can still interrupt it, so the
 * per-attempt timeout and the caller's abort cover the body as well as the
 * headers. Cancelling the reader also ends a body that ignores the signal, as
 * one from an injected `fetch` may. A response without a web stream body, as
 * some fetch polyfills return, is read through `text()`.
 */
async function readBody(response: Response, signal: AbortSignal): Promise<string> {
  const stream = response.body as ReadableStream<Uint8Array> | null | undefined;
  if (stream === null) {
    return "";
  }
  if (typeof stream?.getReader !== "function") {
    return await textUntilAborted(response, signal);
  }
  const reader = stream.getReader();
  const cancel = (): void => {
    reader.cancel(signal.reason).catch(() => undefined);
  };
  signal.addEventListener("abort", cancel, { once: true });
  if (signal.aborted) {
    cancel();
  }
  try {
    const decoder = new TextDecoder();
    let text = "";
    for (;;) {
      const chunk = await reader.read();
      if (signal.aborted) {
        throw signal.reason;
      }
      if (chunk.done) {
        return text + decoder.decode();
      }
      text += decoder.decode(chunk.value, { stream: true });
    }
  } catch (error) {
    throw signal.aborted ? signal.reason : error;
  } finally {
    signal.removeEventListener("abort", cancel);
  }
}

function parsePayload(body: ResponseBody): unknown {
  if (!("text" in body) || body.text.trim() === "") {
    return undefined;
  }
  try {
    return JSON.parse(body.text) as unknown;
  } catch {
    return undefined;
  }
}

function sleep(milliseconds: number, signal: AbortSignal | undefined): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted === true) {
      reject(signal.reason);
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, milliseconds);
    function onAbort(): void {
      clearTimeout(timer);
      reject(signal?.reason);
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/** Executes Zelinqa requests: headers, idempotency, retries, timeouts, error mapping. */
export class HttpTransport {
  readonly #apiKey: string;
  readonly #baseUrl: string;
  readonly #timeoutMs: number;
  readonly #maxRetries: number;
  readonly #fetch: Fetch;

  /**
   * `apiKeyEnv` lists the environment variables read, in order, when
   * `options.apiKey` is omitted; a blank one counts as unset.
   */
  public constructor(
    options: ZelinqaClientOptions = {},
    apiKeyEnv: readonly string[] = [API_KEY_ENV],
  ) {
    // Checked first: in a browser, the key itself is the problem.
    if (options.dangerouslyAllowBrowser !== true && runsInBrowser()) {
      throw new Error(BROWSER_REFUSED_MESSAGE);
    }
    const apiKey = options.apiKey ?? readFirstEnv(apiKeyEnv);
    if (apiKey === undefined) {
      throw new TypeError(`An API key is required: pass apiKey or set ${apiKeyEnv.join(" or ")}`);
    }
    if (typeof apiKey !== "string" || apiKey.trim() === "") {
      throw new TypeError("apiKey must not be empty");
    }
    const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
      throw new TypeError("timeoutMs must be greater than zero");
    }
    const maxRetries = options.maxRetries ?? DEFAULT_MAX_RETRIES;
    if (!Number.isInteger(maxRetries) || maxRetries < 0) {
      throw new TypeError("maxRetries must be a non-negative integer");
    }
    const fetchImplementation = options.fetch ?? globalThis.fetch;
    if (typeof fetchImplementation !== "function") {
      throw new TypeError("A Fetch API implementation is required");
    }

    this.#apiKey = apiKey;
    this.#baseUrl = validateBaseUrl(options.baseUrl ?? DEFAULT_BASE_URL);
    this.#timeoutMs = timeoutMs;
    this.#maxRetries = maxRetries;
    this.#fetch = fetchImplementation;
  }

  public get baseUrl(): string {
    return this.#baseUrl;
  }

  /** Never exposes the API key. */
  public toString(): string {
    return `HttpTransport(baseUrl=${this.#baseUrl})`;
  }

  public async requestJson<T>(request: HttpRequest): Promise<T> {
    const { response, body } = await this.#send(request);
    const payload = parsePayload(body);
    if (payload === undefined || typeof payload !== "object" || payload === null) {
      throw new ZelinqaAPIError("Zelinqa API returned a non-JSON response", {
        statusCode: response.status,
        requestId: requestIdFromHeaders(response.headers),
      });
    }
    return payload as T;
  }

  public async requestText(request: HttpRequest): Promise<string> {
    const { body } = await this.#send(request);
    if (!("text" in body)) {
      throw body.error;
    }
    return body.text;
  }

  async #send(request: HttpRequest): Promise<Received> {
    const url = `${this.#baseUrl}${request.path}${buildQueryString(request.query)}`;
    const callerSignal = request.options?.signal;
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.#apiKey}`,
      Accept: request.accept ?? "application/json",
      "User-Agent": USER_AGENT,
    };
    if (request.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (request.mutation === true) {
      // Generated once per logical call and reused across every retry, so a retry
      // can never double a turn, an outcome, a feedback or a publication.
      headers["Idempotency-Key"] = resolveIdempotencyKey(request.options?.idempotencyKey);
    }
    const body = request.body === undefined ? undefined : JSON.stringify(request.body);

    for (let attempt = 0; ; attempt += 1) {
      let received: Received;
      try {
        received = await this.#attempt(url, request.method, headers, body, callerSignal);
      } catch (error) {
        if (callerSignal?.aborted === true) {
          throw error;
        }
        if (attempt >= this.#maxRetries) {
          throw new ZelinqaConnectionError("Unable to reach the Zelinqa API", { cause: error });
        }
        await sleep(backoffMs(attempt), callerSignal);
        continue;
      }

      const { response } = received;
      if (response.ok) {
        return received;
      }

      const payload = parsePayload(received.body);
      const apiError = apiErrorFromResponse(response.status, payload, response.headers);
      if (!RETRIABLE_STATUS_CODES.has(response.status) || attempt >= this.#maxRetries) {
        throw apiError;
      }
      await sleep(backoffMs(attempt, apiError.retryAfter), callerSignal);
    }
  }

  async #attempt(
    url: string,
    method: "GET" | "POST",
    headers: Readonly<Record<string, string>>,
    body: string | undefined,
    callerSignal: AbortSignal | undefined,
  ): Promise<Received> {
    if (callerSignal?.aborted === true) {
      throw callerSignal.reason;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(TIMEOUT_REASON), this.#timeoutMs);
    const forwardAbort = (): void => {
      controller.abort(callerSignal?.reason);
    };
    callerSignal?.addEventListener("abort", forwardAbort, { once: true });
    // The timer and the abort listener stay in place until the body is read.
    try {
      const response = await this.#fetch(url, {
        method,
        headers: { ...headers },
        ...(body === undefined ? {} : { body }),
        signal: controller.signal,
      });
      try {
        return { response, body: { text: await readBody(response, controller.signal) } };
      } catch (error) {
        if (controller.signal.aborted) {
          throw error;
        }
        return { response, body: { error } };
      }
    } finally {
      clearTimeout(timer);
      callerSignal?.removeEventListener("abort", forwardAbort);
    }
  }
}
