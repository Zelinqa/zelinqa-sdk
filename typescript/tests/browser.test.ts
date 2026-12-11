/**
 * Both clients refuse to run in a browser page, where every visitor could read
 * the API key, unless `dangerouslyAllowBrowser: true` says the exposure is
 * accepted. A browser is a runtime where `window` and `document` both exist.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { ZelinqaClient, ZelinqaConfigurationClient } from "../src/index.js";
import { at, jsonResponse, recordFetch, sharedExample, TEST_API_KEY } from "./helpers.js";

const REFUSED = /refuses to run in a browser.*dangerouslyAllowBrowser: true/s;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

function inBrowser(): void {
  vi.stubGlobal("window", {});
  vi.stubGlobal("document", {});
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
] as const)("%s in a browser", (_name, create) => {
  it("refuses to run and says why", () => {
    inBrowser();
    let refused: unknown;
    try {
      create({ apiKey: TEST_API_KEY, fetch: vi.fn() });
    } catch (error) {
      refused = error;
    }
    expect(refused).toBeInstanceOf(Error);
    expect(String(refused)).toMatch(REFUSED);
    expect(String(refused)).toContain("API key");
    expect(String(refused)).not.toContain(TEST_API_KEY);
  });

  it("refuses before looking for a key", () => {
    inBrowser();
    vi.stubEnv("ZELINQA_API_KEY", undefined);
    vi.stubEnv("ZELINQA_CONFIGURATION_API_KEY", undefined);
    expect(() => create({ fetch: vi.fn() })).toThrow(REFUSED);
  });

  it("still refuses with dangerouslyAllowBrowser: false", () => {
    inBrowser();
    expect(() =>
      create({ apiKey: TEST_API_KEY, fetch: vi.fn(), dangerouslyAllowBrowser: false }),
    ).toThrow(REFUSED);
  });

  it("runs with dangerouslyAllowBrowser: true", async () => {
    inBrowser();
    const recorder = recordFetch([() => jsonResponse(sharedExample("SessionNeuve"))]);
    const client = create({
      apiKey: TEST_API_KEY,
      fetch: recorder.fetch,
      dangerouslyAllowBrowser: true,
    });
    await (client instanceof ZelinqaClient
      ? client.getSession("ses_01J8Z")
      : client.getCompilation("cmp_01J8Z"));
    expect(at(recorder.requests, 0).headers.Authorization).toBe(`Bearer ${TEST_API_KEY}`);
  });

  it.each(["window", "document"])("runs where only %s exists", (name) => {
    vi.stubGlobal(name, {});
    expect(() => create({ apiKey: TEST_API_KEY, fetch: vi.fn() })).not.toThrow();
  });
});
