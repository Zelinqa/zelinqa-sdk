import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type NextResponse, ZelinqaClient } from "../src/index.js";
import { at, jsonResponse, parseBody, recordFetch, sharedExample } from "./helpers.js";
import { typecheckSnippet } from "./typecheck.js";

const readmes = [
  new URL("../../README.md", import.meta.url),
  new URL("../README.md", import.meta.url),
];

/** The README's TypeScript examples: a five-line quickstart, then a console loop. */
function examples(url: URL): readonly [string, string] {
  const source = readFileSync(url, "utf8");
  const blocks = [...source.matchAll(/```ts\n([\s\S]*?)\n```/g)].map((match) => match[1]);
  expect(blocks).toHaveLength(2);
  const [quickstart, loop] = blocks;
  if (!quickstart || !loop) throw new Error("Missing README example");
  return [quickstart, loop];
}

function example(url: URL): string {
  return examples(url)[1];
}

function fiveLines(url: URL): string {
  return examples(url)[0];
}

function decision(type: "open" | "single_choice"): NextResponse {
  const response = structuredClone(sharedExample("DecisionNormale")) as unknown as NextResponse;
  const question = at(response.candidates, 0);
  response.candidates = [question];
  question.type = type;
  if (type === "open") {
    delete question.selection_mode;
  } else {
    question.selection_mode = "single";
  }
  question.choices = type === "open" ? [] : [{ choice_id: "choice_email", label: "Email" }];
  return response;
}

async function runExample(url: URL, reply: string, next: NextResponse) {
  vi.stubEnv("ZELINQA_API_KEY", "readme-test-key");
  const recorder = recordFetch([
    () => jsonResponse(sharedExample("SessionNeuve"), { status: 201 }),
    () => jsonResponse(next),
    () => jsonResponse(sharedExample("DecisionNormale")),
  ]);
  vi.stubGlobal("fetch", recorder.fetch);
  const input = { question: vi.fn(async () => reply), close: vi.fn() };
  const createInterface = vi.fn(() => input);
  const log = vi.fn();
  const source = example(url);
  expect(source).toContain('import { ZelinqaClient } from "@zelinqa/sdk";');
  expect([...source.matchAll(/^import .+;$/gm)]).toHaveLength(3);
  const executable = source.replace(/^import .+;\n/gm, "");
  const result: unknown = runInNewContext(`(async () => { ${executable}\n})()`, {
    ZelinqaClient,
    createInterface,
    stdin: {},
    stdout: {},
    console: { log },
  });
  await result;
  return { recorder, input, createInterface, log };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("keeps the npm and TypeScript quickstarts identical", () => {
  expect(readFileSync(at(readmes, 0), "utf8")).toBe(readFileSync(at(readmes, 1), "utf8"));
});

describe.each(readmes)("README five-line quickstart: %s", (url) => {
  it("is five lines after its import", () => {
    const lines = fiveLines(url)
      .split("\n")
      .filter((line) => line.trim() !== "");
    expect(lines[0]).toBe('import { ZelinqaClient } from "@zelinqa/sdk";');
    expect(lines.slice(1)).toHaveLength(5);
  });

  it("typechecks the documented code with the SDK's public exports", () => {
    expect(typecheckSnippet(fiveLines(url), "readme-quickstart.ts")).toEqual([]);
  });

  it("reads the key from the environment and answers the first question", async () => {
    vi.stubEnv("ZELINQA_API_KEY", "readme-env-key");
    const next = sharedExample("DecisionNormale") as unknown as NextResponse;
    const recorder = recordFetch([
      () => jsonResponse(sharedExample("SessionNeuve"), { status: 201 }),
      () => jsonResponse(next),
      () => jsonResponse(sharedExample("ArretSansQuestion")),
    ]);
    vi.stubGlobal("fetch", recorder.fetch);
    const log = vi.fn();
    const executable = fiveLines(url).replace(/^import .+;\n/gm, "");

    await runInNewContext(`(async () => { ${executable}\n})()`, {
      ZelinqaClient,
      console: { log },
    });

    expect(recorder.requests.map((request) => request.path)).toEqual([
      "/v1/sessions",
      "/v1/sessions/ses_01J8Z/next",
      "/v1/sessions/ses_01J8Z/next",
    ]);
    expect(at(recorder.requests, 0).headers.Authorization).toBe("Bearer readme-env-key");
    const question = at(next.candidates, 0);
    expect(log).toHaveBeenCalledExactlyOnceWith(question.text);
    expect(parseBody(at(recorder.requests, 2))).toMatchObject({
      previous_turn: { decision_id: next.decision_id, question_id: question.question_id },
    });
  });
});

describe.each(readmes)("README example: %s", (url) => {
  it("typechecks the documented code with the SDK's public exports", () => {
    expect(typecheckSnippet(example(url), "readme-example.ts")).toEqual([]);
  });

  it("reads the key from the environment, like the quickstart", async () => {
    expect(example(url)).toContain("const client = new ZelinqaClient();");
    expect(example(url)).not.toContain("apiKey");
    const { recorder } = await runExample(
      url,
      "unused",
      sharedExample("ArretSansQuestion") as unknown as NextResponse,
    );
    expect(at(recorder.requests, 0).headers.Authorization).toBe("Bearer readme-test-key");
  });

  it("submits real text with the pending identifiers and current state version", async () => {
    const next = decision("open");
    const { recorder, input, log } = await runExample(url, "We need to qualify requests", next);
    expect(recorder.requests).toHaveLength(3);
    expect(parseBody(at(recorder.requests, 2))).toMatchObject({
      state_version: next.versions.state_version,
      previous_turn: {
        decision_id: next.decision_id,
        question_id: at(next.candidates, 0).question_id,
        user_text: "We need to qualify requests",
      },
    });
    expect(input.close).toHaveBeenCalledOnce();
    expect(log).toHaveBeenLastCalledWith("ask", sharedExample("DecisionNormale").warnings);
  });

  it("resolves the displayed choice label without an extra request", async () => {
    const { recorder, input } = await runExample(url, "Email", decision("single_choice"));
    expect(recorder.requests).toHaveLength(3);
    expect(parseBody(at(recorder.requests, 2))).toMatchObject({
      previous_turn: { structured_answer: { choice_ids: ["choice_email"] } },
    });
    expect(input.close).toHaveBeenCalledOnce();
  });

  it("reports an empty reply as asked_no_answer", async () => {
    const { recorder, input } = await runExample(url, " \t", decision("open"));
    expect(recorder.requests).toHaveLength(3);
    expect(parseBody(at(recorder.requests, 2))).toMatchObject({
      previous_turn: { outcome: "asked_no_answer" },
    });
    expect(input.close).toHaveBeenCalledOnce();
  });

  it("does not prompt or submit an answer when the engine stops", async () => {
    const next = sharedExample("ArretSansQuestion") as unknown as NextResponse;
    const { recorder, createInterface } = await runExample(url, "unused", next);
    expect(recorder.requests).toHaveLength(2);
    expect(createInterface).not.toHaveBeenCalled();
  });

  it("rejects an unknown choice locally", async () => {
    const next = decision("single_choice");
    await expect(runExample(url, "Unknown", next)).rejects.toThrow(
      "Unknown or ambiguous choice label",
    );
  });
});
