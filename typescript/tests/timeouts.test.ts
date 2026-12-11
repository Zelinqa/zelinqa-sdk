/**
 * The per-attempt timeout and the caller's abort cover the whole response, body
 * included, not only the arrival of the headers.
 *
 * A real HTTP server on 127.0.0.1 sends the status and headers at once, then
 * stalls the body, so the global `fetch` behaves as it does in production.
 */
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it } from "vitest";

import {
  ZelinqaClient,
  ZelinqaConfigurationClient,
  ZelinqaConnectionError,
  ZelinqaServerError,
} from "../src/index.js";
import { sharedExample, TEST_API_KEY } from "./helpers.js";

/** The server finishes a stalled body after this delay; the SDK must not wait for it. */
const STALL_MS = 3_000;

interface StallingServer {
  readonly baseUrl: string;
  /** Requests received so far. */
  hits: number;
}

const servers: Server[] = [];

afterEach(async () => {
  for (const server of servers.splice(0)) {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

/** Answers `status` with `contentType`, sends the first half of `body`, then stalls. */
async function stallingServer(
  status: number,
  contentType: string,
  body: string,
): Promise<StallingServer> {
  const state = { hits: 0 };
  const server = createServer((_request: IncomingMessage, response: ServerResponse) => {
    state.hits += 1;
    const half = Math.floor(body.length / 2);
    response.writeHead(status, { "Content-Type": contentType });
    response.write(body.slice(0, half));
    const timer = setTimeout(() => response.end(body.slice(half)), STALL_MS);
    response.on("close", () => clearTimeout(timer));
  });
  servers.push(server);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address() as AddressInfo;
  return {
    baseUrl: `http://127.0.0.1:${port}`,
    get hits() {
      return state.hits;
    },
  };
}

async function elapsed<T>(run: () => Promise<T>): Promise<{ outcome: unknown; ms: number }> {
  const started = performance.now();
  const outcome = await run().catch((cause: unknown) => cause);
  return { outcome, ms: performance.now() - started };
}

const SESSION = JSON.stringify(sharedExample("SessionNeuve"));

describe("a body that stalls after the headers", () => {
  it("fails getSession near timeoutMs instead of waiting for the body", async () => {
    const server = await stallingServer(200, "application/json", SESSION);
    const runtime = new ZelinqaClient({
      apiKey: TEST_API_KEY,
      baseUrl: server.baseUrl,
      timeoutMs: 500,
      maxRetries: 0,
    });

    const { outcome, ms } = await elapsed(() => runtime.getSession("ses_01J8Z"));

    expect(outcome).toBeInstanceOf(ZelinqaConnectionError);
    expect(ms).toBeGreaterThanOrEqual(450);
    expect(ms).toBeLessThan(1_500);
    expect(server.hits).toBe(1);
  });

  it("stops reading as soon as the caller aborts, without a retry", async () => {
    const server = await stallingServer(200, "application/json", SESSION);
    let markHeaders: () => void = () => undefined;
    const headersReceived = new Promise<void>((resolve) => {
      markHeaders = resolve;
    });
    // The global fetch, observed: the abort must land while the body is read.
    const fetch = async (input: string | URL | Request, init?: RequestInit) => {
      const response = await globalThis.fetch(input, init);
      markHeaders();
      return response;
    };
    const runtime = new ZelinqaClient({ apiKey: TEST_API_KEY, baseUrl: server.baseUrl, fetch });
    const controller = new AbortController();
    const reason = new Error("caller aborted");

    const { outcome, ms } = await elapsed(async () => {
      const pending = runtime.getSession("ses_01J8Z", { signal: controller.signal });
      await headersReceived;
      await new Promise((resolve) => setTimeout(resolve, 50));
      controller.abort(reason);
      return await pending;
    });

    expect(outcome).toBe(reason);
    expect(ms).toBeLessThan(1_500);
    expect(server.hits).toBe(1);
  });

  it("bounds the body of an error response too", async () => {
    const server = await stallingServer(503, "application/json", '{"message":"unavailable"}');
    const runtime = new ZelinqaClient({
      apiKey: TEST_API_KEY,
      baseUrl: server.baseUrl,
      timeoutMs: 300,
      maxRetries: 0,
    });

    const { outcome, ms } = await elapsed(() => runtime.getSession("ses_01J8Z"));

    expect(outcome).toBeInstanceOf(ZelinqaConnectionError);
    expect(outcome).not.toBeInstanceOf(ZelinqaServerError);
    expect(ms).toBeLessThan(1_500);
  });

  it("bounds a CSV export too", async () => {
    const server = await stallingServer(200, "text/csv", "id,text\nq_1,Budget?\n");
    const configuration = new ZelinqaConfigurationClient({
      apiKey: TEST_API_KEY,
      baseUrl: server.baseUrl,
      timeoutMs: 300,
      maxRetries: 0,
    });

    const { outcome, ms } = await elapsed(() => configuration.exportQuestionsCsv());

    expect(outcome).toBeInstanceOf(ZelinqaConnectionError);
    expect(ms).toBeLessThan(1_500);
  });

  it("bounds the body even when the injected fetch ignores the signal", async () => {
    const encoder = new TextEncoder();
    const fetch = async (): Promise<Response> =>
      new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(encoder.encode(SESSION.slice(0, 20)));
          },
        }),
        { headers: { "Content-Type": "application/json" } },
      );
    const runtime = new ZelinqaClient({
      apiKey: TEST_API_KEY,
      baseUrl: "https://api.example.test",
      timeoutMs: 300,
      maxRetries: 0,
      fetch,
    });

    const { outcome, ms } = await elapsed(() => runtime.getSession("ses_01J8Z"));

    expect(outcome).toBeInstanceOf(ZelinqaConnectionError);
    expect(ms).toBeLessThan(1_500);
  });
});

describe("a fetch whose response has no web stream body", () => {
  /** A Response-like object, as some fetch polyfills and hand-written mocks return. */
  function responseLike(text: () => Promise<string>): Response {
    return { ok: true, status: 200, headers: new Headers(), text } as unknown as Response;
  }

  it("reads the body through text()", async () => {
    const runtime = new ZelinqaClient({
      apiKey: TEST_API_KEY,
      baseUrl: "https://api.example.test",
      maxRetries: 0,
      fetch: async () => responseLike(async () => SESSION),
    });

    await expect(runtime.getSession("ses_01J8Z")).resolves.toEqual(JSON.parse(SESSION));
  });

  it("bounds a text() that never settles", async () => {
    const runtime = new ZelinqaClient({
      apiKey: TEST_API_KEY,
      baseUrl: "https://api.example.test",
      timeoutMs: 300,
      maxRetries: 0,
      fetch: async () => responseLike(() => new Promise<string>(() => undefined)),
    });

    const { outcome, ms } = await elapsed(() => runtime.getSession("ses_01J8Z"));

    expect(outcome).toBeInstanceOf(ZelinqaConnectionError);
    expect(ms).toBeLessThan(1_500);
  });
});
