import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ZelinqaClient, ZelinqaConfigurationClient } from "../src/index.js";
import {
  at,
  jsonResponse,
  parseBody,
  recordFetch,
  responseExample,
  sharedExample,
} from "./helpers.js";
import { typecheckSnippet } from "./typecheck.js";

const GUIDE = new URL("../docs/usage.md", import.meta.url);

/** The single guide example containing `marker`. */
function guideExample(marker: string): string {
  const source = readFileSync(GUIDE, "utf8");
  const blocks = [...source.matchAll(/```ts\n([\s\S]*?)\n```/g)]
    .map((match) => match[1] ?? "")
    .filter((code) => code.includes(marker));
  expect(blocks).toHaveLength(1);
  return at(blocks, 0);
}

async function run(source: string, globals: Record<string, unknown>): Promise<void> {
  const executable = source.replace(/^import .+;\n/gm, "");
  await runInNewContext(`(async () => { ${executable}\n})()`, globals);
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const SESSION_EXAMPLE = "session.setAttributes(";
const CONFIGURATION_EXAMPLE = 'entity: "attribute"';

describe("visitor attributes guide", () => {
  it.each([SESSION_EXAMPLE, CONFIGURATION_EXAMPLE])(
    "typechecks the example containing %s with the SDK's public exports",
    (marker) => {
      expect(typecheckSnippet(guideExample(marker), "usage-attributes-example.ts")).toEqual([]);
    },
  );

  it("starts a session with attributes and updates them", async () => {
    const updated = structuredClone(sharedExample("SessionNeuve")) as {
      versions: { state_version: number };
    };
    updated.versions.state_version = 5;
    const recorder = recordFetch([
      () => jsonResponse(sharedExample("SessionNeuve"), { status: 201 }),
      () => jsonResponse(sharedExample("DecisionNormale")),
      () => jsonResponse(updated),
    ]);
    vi.stubGlobal("fetch", recorder.fetch);
    const log = vi.fn();
    const source = guideExample(SESSION_EXAMPLE);
    expect(source).toContain('import { ZelinqaClient } from "@zelinqa/sdk";');

    await run(source, {
      ZelinqaClient,
      console: { log },
      process: { env: { ZELINQA_API_KEY: "guide-test-key" } },
    });

    expect(recorder.requests.map((request) => request.path)).toEqual([
      "/v1/sessions",
      "/v1/sessions/ses_01J8Z/next",
      "/v1/sessions/ses_01J8Z/events",
    ]);
    expect(parseBody(at(recorder.requests, 0))).toEqual({
      client_reference: "crm-lead-8844",
      attributes: { "Customer type": "Business" },
    });
    expect(parseBody(at(recorder.requests, 2))).toEqual({
      state_version: 4,
      client_updates: { attributes: { customer_type: "Individual" } },
    });
    expect(log).toHaveBeenCalledWith(true);
  });

  it("creates attributes, sorts a question and lists the sorted questions", async () => {
    const changes = responseExample("/v1/configuration/changes", "post", "200");
    const filed = {
      id: "q_company_number",
      text: "What is your company registration number?",
      type: "open",
      selection_mode: null,
      source: "user",
      dimension_id: "so_profil",
      active: true,
      choices: [],
      attribute_values: { customer_type: ["Business"] },
    };
    const recorder = recordFetch([
      () => jsonResponse(changes),
      () =>
        jsonResponse({
          ...sharedExample("PageDeQuestions"),
          state: "draft",
          questions: [filed],
          total: 1,
        }),
    ]);
    vi.stubGlobal("fetch", recorder.fetch);
    const log = vi.fn();
    const source = guideExample(CONFIGURATION_EXAMPLE);
    expect(source).toContain('import { ZelinqaConfigurationClient } from "@zelinqa/sdk";');

    await run(source, {
      ZelinqaConfigurationClient,
      console: { log },
      process: { env: { ZELINQA_CONFIGURATION_API_KEY: "guide-test-key" } },
    });

    expect(recorder.requests.map((request) => request.path)).toEqual([
      "/v1/configuration/changes",
      "/v1/configuration/questions",
    ]);
    expect(parseBody(at(recorder.requests, 0))).toEqual({
      changes: [
        {
          entity: "attribute",
          operation: "create",
          attribute: { id: "customer_type", name: "Customer type", question_id: "q_customer_type" },
        },
        {
          entity: "question",
          operation: "update",
          question: { id: "q_company_number", attribute_values: { customer_type: ["Business"] } },
        },
        {
          entity: "attribute",
          operation: "create",
          attribute: { name: "Channel", values: ["Web", "Branch"] },
        },
      ],
    });
    expect(Object.fromEntries(new URL(at(recorder.requests, 1).url).searchParams)).toEqual({
      state: "draft",
      attribute_id: "customer_type",
      attribute_value: "Business",
    });
    const created = changes.created as { change_index: number; entity: string }[];
    for (const element of created) {
      expect(log).toHaveBeenCalledWith(element.change_index, element.entity);
    }
    expect(log).toHaveBeenLastCalledWith(["q_company_number"]);
  });
});

const KEEP_ALIVE_EXAMPLE = "keepAliveTimeout: 50_000";

describe("keep-alive recipe", () => {
  it("sends every request through undici's fetch with a 50 s keep-alive agent", async () => {
    vi.stubEnv("ZELINQA_API_KEY", "guide-test-key");
    const source = guideExample(KEEP_ALIVE_EXAMPLE);
    expect(source).toContain('import { Agent, fetch, type RequestInit } from "undici";');
    // undici is not a dependency of the SDK: stand-ins record how it is used.
    class Agent {
      public constructor(public readonly options: unknown) {}
    }
    const undiciFetch = vi.fn(async (_url: string, _init: Record<string, unknown>) =>
      jsonResponse(sharedExample("SessionNeuve")),
    );
    const executable = ts.transpileModule(
      `${source.replace(/^import .+;\n/gm, "")}\nawait client.getSession("ses_01J8Z");`,
      { compilerOptions: { target: ts.ScriptTarget.ES2022 } },
    ).outputText;

    await run(executable, { Agent, fetch: undiciFetch, ZelinqaClient });

    expect(undiciFetch).toHaveBeenCalledOnce();
    const [url, init] = at(undiciFetch.mock.calls, 0);
    expect(url).toBe("https://api.zelinqa.ai/v1/sessions/ses_01J8Z");
    expect(init.dispatcher).toBeInstanceOf(Agent);
    expect((init.dispatcher as Agent).options).toEqual({ keepAliveTimeout: 50_000 });
    expect(init.headers).toMatchObject({ Authorization: "Bearer guide-test-key" });
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });
});
