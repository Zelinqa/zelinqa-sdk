import { describe, expect, it } from "vitest";

import {
  type NextRequest,
  type Session,
  type SessionAttribute,
  type SessionCreateRequest,
  type SessionEventsRequest,
  type VisitorAttributes,
  ZelinqaAttributeUnknownError,
  ZelinqaAttributeValueUnknownError,
  ZelinqaClient,
  ZelinqaConfigurationClient,
} from "../src/index.js";
import {
  at,
  csvResponseExample,
  jsonResponse,
  parseBody,
  recordFetch,
  requestExample,
  sharedExample,
  TEST_API_KEY,
  TEST_BASE_URL,
  textResponse,
} from "./helpers.js";

const SESSION_NEUVE = sharedExample("SessionNeuve");
const DECISION_NORMALE = sharedExample("DecisionNormale");
const QUESTION_PAGE = sharedExample("PageDeQuestions");
const ATTRIBUTE_UNKNOWN = sharedExample("AttributInconnu");
const ATTRIBUTE_VALUE_UNKNOWN = sharedExample("ValeurDAttributInconnue");

type Fetch = ReturnType<typeof recordFetch>["fetch"];

function runtime(fetch: Fetch): ZelinqaClient {
  return new ZelinqaClient({ apiKey: TEST_API_KEY, baseUrl: TEST_BASE_URL, maxRetries: 0, fetch });
}

function configuration(fetch: Fetch): ZelinqaConfigurationClient {
  return new ZelinqaConfigurationClient({
    apiKey: TEST_API_KEY,
    baseUrl: TEST_BASE_URL,
    maxRetries: 0,
    fetch,
  });
}

function stateAt(stateVersion: number): Record<string, unknown> {
  const state = structuredClone(SESSION_NEUVE) as { versions: { state_version: number } };
  state.versions.state_version = stateVersion;
  return state;
}

function query(url: string): Record<string, string> {
  return Object.fromEntries(new URL(url).searchParams);
}

describe("sessions with visitor attributes", () => {
  it("creates a session with the attributes the caller knows", async () => {
    const recorder = recordFetch([() => jsonResponse(SESSION_NEUVE, { status: 201 })]);
    const body = requestExample(
      "/v1/sessions",
      "post",
      "attributs_connus",
    ) as unknown as SessionCreateRequest;

    await runtime(recorder.fetch).createSession(body);

    expect(parseBody(at(recorder.requests, 0))).toEqual(body);
  });

  it("starts a session handle with typed attributes", async () => {
    const recorder = recordFetch([() => jsonResponse(SESSION_NEUVE, { status: 201 })]);
    const attributes: VisitorAttributes = { customer_type: ["Professionnel"] };

    const session = await runtime(recorder.fetch).startSession({ attributes });

    expect(session.stateVersion).toBe(0);
    expect(parseBody(at(recorder.requests, 0))).toEqual({ attributes });
  });

  it("raises the unknown attribute error from createSession", async () => {
    const recorder = recordFetch([() => jsonResponse(ATTRIBUTE_UNKNOWN, { status: 422 })]);

    const error = await runtime(recorder.fetch)
      .createSession({ attributes: { Secteur: "Industrie" } })
      .catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(ZelinqaAttributeUnknownError);
    expect((error as ZelinqaAttributeUnknownError).details).toEqual(ATTRIBUTE_UNKNOWN.details);
  });

  it("sends attributes learned during a turn with next", async () => {
    const recorder = recordFetch([() => jsonResponse(DECISION_NORMALE)]);
    const body = requestExample(
      "/v1/sessions/{session_id}/next",
      "post",
      "attribut_appris_en_cours",
    ) as unknown as NextRequest;

    await runtime(recorder.fetch).next("ses_01J8Z", body);

    expect(parseBody(at(recorder.requests, 0))).toEqual(body);
  });

  it("raises the unknown value error from next", async () => {
    const recorder = recordFetch([() => jsonResponse(ATTRIBUTE_VALUE_UNKNOWN, { status: 422 })]);

    const error = await runtime(recorder.fetch)
      .next("ses_01J8Z", {
        state_version: 7,
        client_updates: { attributes: { "Type de client": "Association" } },
      })
      .catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(ZelinqaAttributeValueUnknownError);
  });

  it("sends the documented attribute update with applyEvents", async () => {
    const recorder = recordFetch([() => jsonResponse(stateAt(3))]);
    const body = requestExample(
      "/v1/sessions/{session_id}/events",
      "post",
      "attribut_connu_du_client",
    ) as unknown as SessionEventsRequest;

    await runtime(recorder.fetch).applyEvents("ses_01J8Z", body);

    expect(parseBody(at(recorder.requests, 0))).toEqual(body);
  });
});

describe("Session.setAttributes", () => {
  it("applies the attributes without a turn and adopts the new state", async () => {
    const recorder = recordFetch([
      () => jsonResponse(SESSION_NEUVE, { status: 201 }),
      () => jsonResponse(DECISION_NORMALE),
      () => jsonResponse(stateAt(5)),
    ]);
    const session = await runtime(recorder.fetch).startSession();
    await session.next();
    expect(session.pendingDecision).not.toBeNull();

    const state = await session.setAttributes(
      { "Type de client": "Professionnel" },
      { idempotencyKey: "attributes-1" },
    );

    const request = at(recorder.requests, 2);
    expect(request.path).toBe("/v1/sessions/ses_01J8Z/events");
    expect(request.headers["Idempotency-Key"]).toBe("attributes-1");
    expect(parseBody(request)).toEqual({
      state_version: 4,
      client_updates: { attributes: { "Type de client": "Professionnel" } },
    });
    expect(state.versions.state_version).toBe(5);
    expect(session.stateVersion).toBe(5);
    expect(session.state).toEqual(state);
    expect(session.pendingDecision).toBeNull();
  });

  it("leaves the handle untouched when a value is unknown", async () => {
    const recorder = recordFetch([
      () => jsonResponse(SESSION_NEUVE, { status: 201 }),
      () => jsonResponse(DECISION_NORMALE),
      () => jsonResponse(ATTRIBUTE_VALUE_UNKNOWN, { status: 422 }),
    ]);
    const session = await runtime(recorder.fetch).startSession();
    await session.next();

    const error = await session
      .setAttributes({ "Type de client": "Association" })
      .catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(ZelinqaAttributeValueUnknownError);
    expect((error as ZelinqaAttributeValueUnknownError).details.allowed_values).toEqual([
      "Particulier",
      "Professionnel",
    ]);
    expect(session.stateVersion).toBe(4);
    expect(session.pendingDecision?.decision_id).toBe("dec_7f2a");
  });
});

describe("empty attributes", () => {
  const EMPTY_ATTRIBUTES_MESSAGE = "attributes must name at least one attribute";

  it.each<[string, (client: ZelinqaClient) => Promise<unknown>]>([
    ["createSession", (client) => client.createSession({ attributes: {} })],
    ["startSession", (client) => client.startSession({ attributes: {} })],
    [
      "next",
      (client) =>
        client.next("ses_01J8Z", { state_version: 0, client_updates: { attributes: {} } }),
    ],
    [
      "applyEvents",
      (client) =>
        client.applyEvents("ses_01J8Z", { state_version: 0, client_updates: { attributes: {} } }),
    ],
  ])("ZelinqaClient.%s refuses an empty attributes object before sending", async (_, call) => {
    const recorder = recordFetch([() => jsonResponse(SESSION_NEUVE, { status: 201 })]);

    const error = await call(runtime(recorder.fetch)).catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(TypeError);
    expect((error as TypeError).message).toBe(EMPTY_ATTRIBUTES_MESSAGE);
    expect(recorder.requests).toHaveLength(0);
  });

  it.each<[string, (session: Session) => Promise<unknown>]>([
    ["setAttributes", (session) => session.setAttributes({})],
    ["next", (session) => session.next({ client_updates: { attributes: {} } })],
    ["applyEvents", (session) => session.applyEvents({ client_updates: { attributes: {} } })],
  ])("Session.%s refuses an empty attributes object before sending", async (_, call) => {
    const recorder = recordFetch([() => jsonResponse(SESSION_NEUVE, { status: 201 })]);
    const session = await runtime(recorder.fetch).startSession();

    const error = await call(session).catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(TypeError);
    expect((error as TypeError).message).toBe(EMPTY_ATTRIBUTES_MESSAGE);
    expect(recorder.requests).toHaveLength(1);
    expect(session.stateVersion).toBe(0);
  });
});

describe("question filters by attribute", () => {
  it("serialises the attribute filters of listQuestions", async () => {
    const recorder = recordFetch([() => jsonResponse(QUESTION_PAGE)]);

    await configuration(recorder.fetch).listQuestions({
      state: "draft",
      attribute_id: "customer_type",
      attribute_value: "Professionnel",
      include_unassigned: true,
    });

    expect(query(at(recorder.requests, 0).url)).toEqual({
      state: "draft",
      attribute_id: "customer_type",
      attribute_value: "Professionnel",
      include_unassigned: "true",
    });
  });

  it("keeps the attribute filters on every page of iterateQuestions", async () => {
    const recorder = recordFetch([
      () => jsonResponse({ ...QUESTION_PAGE, next_cursor: "cur_2" }),
      () => jsonResponse({ ...QUESTION_PAGE, next_cursor: null }),
    ]);

    for await (const _question of configuration(recorder.fetch).iterateQuestions({
      attribute_id: "customer_type",
      attribute_value: "Particulier",
    })) {
      // drain every page
    }

    expect(recorder.requests).toHaveLength(2);
    expect(query(at(recorder.requests, 1).url)).toEqual({
      attribute_id: "customer_type",
      attribute_value: "Particulier",
      cursor: "cur_2",
    });
  });

  it("keeps the attribute filters on the CSV export", async () => {
    const recorder = recordFetch([() => textResponse(csvResponseExample())]);

    await configuration(recorder.fetch).exportQuestionsCsv({
      attribute_id: "customer_type",
      include_unassigned: false,
    });

    expect(query(at(recorder.requests, 0).url)).toEqual({
      attribute_id: "customer_type",
      include_unassigned: "false",
      format: "csv",
    });
  });
});

describe("known attributes in the session state", () => {
  const known: SessionAttribute = {
    id: "attr_type_client",
    name: "Type de client",
    values: ["Professionnel"],
    source: "client",
  };

  it("reads them with getSession", async () => {
    const recorder = recordFetch([() => jsonResponse({ ...SESSION_NEUVE, attributes: [known] })]);
    const state = await runtime(recorder.fetch).getSession("ses_01J8Z");
    expect(state.attributes).toEqual([known]);
  });

  it("returns them from setAttributes and keeps them on the handle", async () => {
    const recorder = recordFetch([
      () => jsonResponse(SESSION_NEUVE, { status: 201 }),
      () => jsonResponse({ ...SESSION_NEUVE, attributes: [known] }),
    ]);
    const session = await runtime(recorder.fetch).startSession();
    const state = await session.setAttributes({ "Type de client": "Professionnel" });
    expect(state.attributes.map((attribute) => attribute.name)).toEqual(["Type de client"]);
    expect(session.state?.attributes).toEqual([known]);
  });

  it("is an empty list in the documented new session", () => {
    expect(SESSION_NEUVE.attributes).toEqual([]);
  });
});
