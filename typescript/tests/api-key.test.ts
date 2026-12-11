/**
 * Both clients read `ZELINQA_API_KEY` from the environment when `apiKey` is
 * omitted, through a lookup that never throws: a runtime without `process`, or
 * one that refuses access to the environment, behaves as if it were unset.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { ZelinqaClient, ZelinqaConfigurationClient } from "../src/index.js";
import {
  at,
  jsonResponse,
  recordFetch,
  sharedExample,
  TEST_API_KEY,
  TEST_BASE_URL,
} from "./helpers.js";

const ENV_KEY = "nbq_live_key_from_the_environment";
const MISSING_KEY = /pass apiKey or set ZELINQA_API_KEY/;

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function sessionFetch() {
  return recordFetch([() => jsonResponse(sharedExample("SessionNeuve"))]);
}

/** Replaces `globalThis.process` for one synchronous call only. */
function withProcess<T>(value: unknown, run: () => T): T {
  vi.stubGlobal("process", value);
  try {
    return run();
  } finally {
    vi.unstubAllGlobals();
  }
}

describe.each([
  [
    "ZelinqaClient",
    (options?: ConstructorParameters<typeof ZelinqaClient>[0]) => new ZelinqaClient(options),
  ],
  [
    "ZelinqaConfigurationClient",
    (options?: ConstructorParameters<typeof ZelinqaConfigurationClient>[0]) =>
      new ZelinqaConfigurationClient(options),
  ],
] as const)("%s API key", (_name, create) => {
  it("reads ZELINQA_API_KEY when apiKey is omitted", async () => {
    vi.stubEnv("ZELINQA_API_KEY", ENV_KEY);
    const recorder = sessionFetch();
    vi.stubGlobal("fetch", recorder.fetch);

    const client = create();
    await (client instanceof ZelinqaClient
      ? client.getSession("ses_01J8Z")
      : client.getCompilation("cmp_01J8Z"));

    expect(at(recorder.requests, 0).headers.Authorization).toBe(`Bearer ${ENV_KEY}`);
    expect(String(client)).not.toContain(ENV_KEY);
  });

  it("prefers an explicit apiKey to the environment", async () => {
    vi.stubEnv("ZELINQA_API_KEY", ENV_KEY);
    const recorder = sessionFetch();

    const client = create({ apiKey: TEST_API_KEY, baseUrl: TEST_BASE_URL, fetch: recorder.fetch });
    await (client instanceof ZelinqaClient
      ? client.getSession("ses_01J8Z")
      : client.getCompilation("cmp_01J8Z"));

    expect(at(recorder.requests, 0).headers.Authorization).toBe(`Bearer ${TEST_API_KEY}`);
  });

  it("still rejects a blank apiKey instead of falling back", () => {
    vi.stubEnv("ZELINQA_API_KEY", ENV_KEY);
    expect(() => create({ apiKey: "  " })).toThrow(new TypeError("apiKey must not be empty"));
  });

  it("asks for a key when the variable is unset or blank", () => {
    vi.stubEnv("ZELINQA_API_KEY", undefined);
    expect(() => create()).toThrow(TypeError);
    expect(() => create()).toThrow(MISSING_KEY);
    vi.stubEnv("ZELINQA_API_KEY", "   ");
    expect(() => create()).toThrow(MISSING_KEY);
  });

  it("works where process is undefined", () => {
    const fetch = vi.fn();
    expect(() => withProcess(undefined, () => create({ fetch }))).toThrow(MISSING_KEY);
    const client = withProcess(undefined, () => create({ apiKey: TEST_API_KEY, fetch }));
    expect(client.baseUrl).toBe("https://api.zelinqa.ai");
  });

  it("treats an environment it may not read as unset", () => {
    const denied = {
      get env(): never {
        throw new Error("Requires env access");
      },
    };
    expect(() => withProcess(denied, () => create({ fetch: vi.fn() }))).toThrow(MISSING_KEY);
  });
});
