/**
 * Both clients read `ZELINQA_API_KEY` from the environment when `apiKey` is
 * omitted, through a lookup that never throws: a runtime without `process`, or
 * one that refuses access to the environment, behaves as if it were unset. The
 * configuration client reads `ZELINQA_CONFIGURATION_API_KEY` first, as the
 * Python configuration client does.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ZelinqaClient, ZelinqaConfigurationClient } from "../src/index.js";
import {
  at,
  jsonResponse,
  recordFetch,
  sharedExample,
  TEST_API_KEY,
  TEST_BASE_URL,
} from "./helpers.js";

const ENV_KEY = "key_from_the_environment";
const CONFIGURATION_ENV_KEY = "configuration_key_from_the_environment";
const MISSING_KEY = /pass apiKey or set (ZELINQA_CONFIGURATION_API_KEY or )?ZELINQA_API_KEY$/;

beforeEach(() => {
  // The developer's shell must not leak into these tests.
  vi.stubEnv("ZELINQA_API_KEY", undefined);
  vi.stubEnv("ZELINQA_CONFIGURATION_API_KEY", undefined);
});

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

describe("ZelinqaConfigurationClient configuration key", () => {
  async function authorization(env: Readonly<Record<string, string | undefined>>) {
    for (const [name, value] of Object.entries(env)) {
      vi.stubEnv(name, value);
    }
    const recorder = sessionFetch();
    vi.stubGlobal("fetch", recorder.fetch);
    await new ZelinqaConfigurationClient().getCompilation("cmp_01J8Z");
    return at(recorder.requests, 0).headers.Authorization;
  }

  it("reads ZELINQA_CONFIGURATION_API_KEY before ZELINQA_API_KEY", async () => {
    await expect(
      authorization({
        ZELINQA_API_KEY: ENV_KEY,
        ZELINQA_CONFIGURATION_API_KEY: CONFIGURATION_ENV_KEY,
      }),
    ).resolves.toBe(`Bearer ${CONFIGURATION_ENV_KEY}`);
  });

  it("reads ZELINQA_CONFIGURATION_API_KEY alone", async () => {
    await expect(
      authorization({ ZELINQA_CONFIGURATION_API_KEY: CONFIGURATION_ENV_KEY }),
    ).resolves.toBe(`Bearer ${CONFIGURATION_ENV_KEY}`);
  });

  it.each([undefined, "  "])(
    "falls back to ZELINQA_API_KEY when the configuration key is %j",
    async (configurationKey) => {
      await expect(
        authorization({
          ZELINQA_API_KEY: ENV_KEY,
          ZELINQA_CONFIGURATION_API_KEY: configurationKey,
        }),
      ).resolves.toBe(`Bearer ${ENV_KEY}`);
    },
  );

  it("names both variables when neither is set", () => {
    expect(() => new ZelinqaConfigurationClient()).toThrow(
      new TypeError(
        "An API key is required: pass apiKey or set ZELINQA_CONFIGURATION_API_KEY or ZELINQA_API_KEY",
      ),
    );
  });

  it("is never read by the runtime client", () => {
    vi.stubEnv("ZELINQA_CONFIGURATION_API_KEY", CONFIGURATION_ENV_KEY);
    expect(() => new ZelinqaClient()).toThrow(
      new TypeError("An API key is required: pass apiKey or set ZELINQA_API_KEY"),
    );
  });
});
