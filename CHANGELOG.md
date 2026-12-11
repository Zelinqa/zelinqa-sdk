# Changelog

## 1.3.0 — 2026-12-11

- Configuration: attributes have `required`, whether their linked question is
  required. `True` by default: the linked question is asked first and the goal
  waits for its answer. With `False`, it is asked only when useful and the
  conversation can reach the goal without it. `get_configuration()` /
  `getConfiguration()` return it, and `AttributePatch` / attribute changes
  accept it; `False` needs a linked question. In Python, a configuration from
  an API that predates the field reads as `True`.

## 1.2.0 — 2026-12-11

- Sessions: the session state returns `attributes`, the visitor attributes
  whose value is known, in configuration order. Each `SessionAttribute` has
  `id`, `name`, `values` (the choice labels of the linked question) and
  `source`: `client` when the calling system gave the latest value, `inferred`
  when Zelinqa took it from the conversation. `get_session()` / `getSession()`,
  `create_session()` / `createSession()`, `apply_events()` / `applyEvents()`
  and `set_attributes()` / `setAttributes()` return it. In Python, a state from
  an API that predates the field reads as an empty list.

## 1.1.0 — 2026-12-11

Visitor attributes: characteristics of the visitor, such as a customer type,
that decide which questions are asked. Every new field is optional, and a
domain without attributes works exactly as before.

- Sessions: `create_session()` and `start_session()` (Python, sync and async)
  take `attributes`, the values the calling system already knows, keyed by
  attribute id or name; in TypeScript, `createSession()` and `startSession()`
  accept the same field. The new `Session.set_attributes()` and
  `AsyncSession.set_attributes()` (Python) and `Session.setAttributes()`
  (TypeScript) give or correct attributes
  during the conversation without consuming a turn: they send
  `client_updates.attributes` to `/events` with the tracked `state_version` and
  adopt the returned state. `client_updates.attributes` is also accepted by
  `next()` and `apply_events()` / `applyEvents()`.
- Configuration: attributes are created, updated and deleted with
  `apply_changes()` / `applyChanges()`; questions are sorted under values, and
  dimensions (sub-goals) reserved for values, with `attribute_values`. An explicit `question_id=None` (Python) or
  `question_id: null` detaches the linked question. `get_configuration()`
  returns `attributes`, and each question and dimension its `attribute_values`.
- Question listing: `list_questions`, `iter_questions` and
  `export_questions_csv` (Python, sync and async) take `attribute_id`,
  `attribute_value` and `include_unassigned`; in TypeScript, the same fields
  are part of `ListQuestionsQuery`, used by `listQuestions`, `iterateQuestions`
  and `exportQuestionsCsv`.
- Errors: the new codes `attribute_unknown` and `attribute_value_unknown`,
  returned by session creation, `/next` and `/events`, raise
  `ZelinqaAttributeUnknownError` and `ZelinqaAttributeValueUnknownError`, both
  subclasses of `ZelinqaValidationError`.
- Python: models for the new schemas, `ConfiguredAttribute`, `AttributeChange`
  and `AttributePatch`, plus the `AttributeValue`, `AttributeValues`,
  `VisitorAttributeChoice` and `VisitorAttributes` aliases.
  `ConfigurationResponse.attributes`, `ConfiguredQuestion.attribute_values` and
  `Dimension.attribute_values` default to `None`. `SessionCreateRequest`,
  `ClientUpdates`, `QuestionPatch` and `DimensionPatch` accept the new fields,
  and `ConfigurationChange` includes `AttributeChange`.
- TypeScript: new exported types `AttributeChange`, `AttributeValue`,
  `AttributeValues`, `ConfiguredAttribute`, `VisitorAttributeChoice` and
  `VisitorAttributes`.
- Enumerations: `"attribute"` is added to `ConfigurationAuditResourceType` and to
  the `ConfigurationIssue` entity.

Identifiers generated on create:

- `POST /v1/configuration/changes`: `id` is optional when creating a dimension,
  a question, a success information or an attribute, and when sending a
  choice. Zelinqa generates an identifier and returns it in the new `created`
  field of the response, with the position of the operation (`change_index`)
  and, for a question, the ids of its choices. `id` stays required on `update`
  and `delete`: the API answers `422` without it, and the Python SDK rejects
  such a change before sending it.
- Python: new models `ConfiguredChoiceInput`, `ConfigurationCreatedElement` and
  `ConfigurationCreatedChoice`, and the open `ConfigurationCreatedEntity` alias.
  `ConfigurationChangesResponse.created` is `None` when the response has no
  such field, as in the replay of a request recorded before it existed.
  `QuestionPatch.choices` validates a mapping as a `ConfiguredChoiceInput`,
  like the other request models; a `ConfiguredChoice`
  read from the configuration is still accepted, and the field is typed as a
  `Sequence` so that a `list[ConfiguredChoice]` still type-checks.
- TypeScript: new exported types `ConfiguredChoiceInput` and
  `ConfigurationCreatedElement`; `ConfigurationChangesResponse.created` is
  optional.

Requests, errors and responses:

- Errors: when a response has no `X-Request-Id` header, `request_id`
  (Python) and `requestId` (TypeScript) fall back to the `apigw-requestid`
  header. The `401` and `403` answered by the API gateway itself carry only
  that header, so these errors now give a request id to quote to support.
- Python: opening a connection now times out after 5 seconds, or after
  `timeout` when it is shorter. `timeout` keeps its meaning for each read,
  write and wait for a pooled connection, so an unreachable host no longer
  holds each attempt for the full 30 seconds.
- Python: an idle connection now stays in the pool for 50 seconds, instead of
  httpx's default 5, in the sync and the async clients. A conversation that
  calls the API every few seconds reuses its connection instead of opening a
  new one, with a new TLS handshake, for each call. The pool sizes keep
  httpx's defaults: 100 connections, 20 of them idle.
- Python: a request whose connection the server closed before sending any
  response, as when it closes a pooled connection the client was about to
  reuse, is sent again once, at once, on a new connection, instead of
  failing with `ZelinqaConnectionError` when `max_retries=0` or waiting for
  the backoff. This extra attempt does not count against `max_retries` and
  happens at most once per call. It is safe because a `GET` only reads and
  every mutation sends the same `Idempotency-Key` on each attempt.
- Python: response models keep the fields a later API release adds instead of
  dropping them, as the TypeScript SDK already exposes them: read them in
  `model_extra`. `model_dump()` and `model_dump_json()` now include them.
  Request models still refuse unknown fields, and a `ConfiguredChoice` read
  from the configuration and sent back in a change still sends only its
  documented fields.
- Python: request models no longer check lengths, numbers of items or numeric
  ranges, such as `max_turns` between 1 and 100, at most 10 `attributes` or a
  choice label of at most 500 characters. The API judges them and answers
  `422` (`ZelinqaValidationError`) when a value is out of its range, so a limit
  the API raises needs no new SDK release. The structure is still checked
  before any request: types, required fields, enumerations, fields that
  exclude each other, and the values that cannot be empty, such as
  `attributes={}`, an empty string or an empty `choice_ids` list.
  `state_version`, `expected_draft_revision` and `order_position` still cannot
  be negative. Response models are unchanged.
- Python: the SDK's own checks raise the new `ZelinqaUsageError`, exported
  from `zelinqa`, instead of a plain `ValueError`: an answer without the
  `user_text` it needs or with a blank one, an unknown choice label, a
  `poll_interval` or `timeout` not greater than zero, an empty API key,
  idempotency key or identifier, an invalid `base_url`. It subclasses both
  `ZelinqaError` and `ValueError`, so `except ValueError` keeps catching it,
  and the messages are unchanged. A body refused by its request model still
  raises `pydantic.ValidationError`, also a `ValueError`.
- TypeScript: `timeoutMs` and the `signal` you pass now also cover reading the
  response body, not only waiting for the headers. A body that stalls ends
  the attempt once `timeoutMs` has elapsed, with `ZelinqaConnectionError`
  after the retries, and aborting the signal while the body is read rejects
  at once with its reason. Both used to wait for the end of the body.
- TypeScript: `new ZelinqaClient()` and `new ZelinqaConfigurationClient()`
  read the `ZELINQA_API_KEY` environment variable when `apiKey` is omitted, as
  the Python clients do; `apiKey` is now optional in `ZelinqaClientOptions`.
  The lookup never throws: where `process` is undefined, or the environment
  cannot be read, the variable counts as unset and the constructor asks for a
  key. An explicit `apiKey` always wins, and a blank one is still refused.
- TypeScript: `new ZelinqaConfigurationClient()` reads
  `ZELINQA_CONFIGURATION_API_KEY` first, then `ZELINQA_API_KEY`, as the Python
  configuration client does. A blank variable counts as unset, and the error
  for a missing key names both variables. `ZelinqaClient` still reads only
  `ZELINQA_API_KEY`.
- TypeScript: `ZelinqaClient` and `ZelinqaConfigurationClient` refuse to run
  in a browser, where every visitor could read the API key: where `window` and
  `document` both exist, the constructor throws an `Error` that explains why.
  The new `dangerouslyAllowBrowser: true` option lets them run anyway, for a
  key you accept to expose or a test environment that simulates a browser.
  Server runtimes such as Node.js, which define no `document`, are unaffected.
- READMEs: a five-line quickstart (client, session, first question, reply)
  now comes before the complete console example, in Python and TypeScript.
  Both are executed by the test suites. The TypeScript console example no
  longer passes `apiKey: process.env.ZELINQA_API_KEY ?? ""`: the client reads
  the variable itself.

Consistency between the Python and TypeScript SDKs:

- Python: `DomainMetadata` is exported from the `zelinqa` package root, like
  the other models.
- Python: `wait_for_compilation()` (sync and async) now rejects a
  `poll_interval` of zero or NaN with a `ZelinqaUsageError`, a `ValueError`,
  before any request, as `waitForCompilation()` already rejects
  `pollIntervalMs: 0`. `poll_interval` must be greater than zero.
- TypeScript: `ZelinqaIdempotencyKeyReusedError.idempotencyKey` gives the
  reused key, read from `details.idempotency_key`, like `idempotency_key` in
  Python.
- Python: `answer_turn()`, `Session.answer()` and `AsyncSession.answer()` now
  reject a `user_text` made only of whitespace with a `ZelinqaUsageError`, a
  `ValueError`, for every question type and before any request, as
  `answerTurn()` already does. A choice question answered with labels only is
  unchanged.
- Both SDKs now refuse an empty `attributes` object (`{}`) before any request,
  wherever attributes are sent: session creation, `set_attributes()` /
  `setAttributes()`, and `client_updates.attributes` in `next()` and
  `apply_events()` / `applyEvents()`. Python raises a pydantic
  `ValidationError`, a `ValueError`, and the `VisitorAttributes` alias now
  requires at least one key; TypeScript throws a `TypeError`. The MCP server
  already required at least one attribute.

Also:

- API contract snapshot synchronized with the current V1 contract, TypeScript
  types regenerated.
- Guides: a visitor attributes section in both guides, whose examples are
  executed by the test suites; creating without ids and reading `created`; the
  error tables list the two attribute errors.
- TypeScript guide: an optional recipe keeps idle connections for 50 seconds
  instead of the 4 seconds of Node.js `fetch`, by passing undici's `fetch`
  with an `Agent({ keepAliveTimeout: 50_000 })` as the `fetch` option. The SDK
  itself still has no runtime dependency.

## 1.0.1 — 2026-09-29

- Python: `StopReason` accepts `max_turns_reached`. When a session reaches
  `max_turns`, `next()` returns `action: "stop"` with
  `stop_reason: "max_turns_reached"`, an empty `candidates` list and no
  `decision_id`; the session status becomes `stopped` and later calls return the
  same stop. Version 1.0.0 rejected this response with a validation error.
- `max_turns_reached` is a stop reason, no longer a `SelectionWarning` value.
- Python: enumerations emitted only by the server are open: their alias is
  `Literal[<documented values>] | str`, so a value added by a later API release
  is returned as a plain string instead of failing validation. This covers
  `StopReason`, `SelectionWarning`, `DegradedReason`, `SessionStatus`,
  `ProgressStatus`, `DimensionEffectiveStatus`, `DimensionOverrideValue`,
  `TargetKind`, `TargetStatus`, `OutcomeSource`, `ConfigurationState`,
  `CompilationStatusValue`, `CompilationErrorCode`, `ConfigurationIssueEntity`,
  `ErrorCode` and the audit enumerations. Enumerations a client sends, and
  `NextAction`, stay closed.
- TypeScript: types regenerated from the updated contract. `StopReason`
  includes `max_turns_reached`; `SelectionWarning` no longer does. No runtime
  change.
- Guides and READMEs describe the stop at `max_turns`.

## 1.0.0 — 2026-09-27

- Python `zelinqa`, TypeScript `@zelinqa/sdk`, `ZelinqaClient` and
  `ZelinqaConfigurationClient`; Python also provides async clients.
- V1 runtime sessions, next question, context/events, progress and feedback.
- `Session.answer` with text or choice labels; IDs stay in the integration layer.
- Open answers require the person's text before a request is sent. Explicit
  `asked_no_answer` and `refused` outcomes remain valid without text for all types.
  Choice-only answers remain supported for closed and semi-open questions.
- Current question metadata: editorial `source` and semi-open `selection_mode`.
- Configuration read/edit/publish, compilation polling, CSV export and audit.
- Typed errors, optimistic concurrency, retry/idempotency support.
- Python errors survive pickling: `ZelinqaAPIError` subclasses and
  `ZelinqaCompilationTimeoutError` cross process boundaries (`multiprocessing`,
  process pools, task queues) with their status, details and derived attributes.
- The 0.9 routes are no longer exposed by the SDKs. The `nbq` and
  `@zelinqa/nbq` 0.9 packages remain separate distributions.

Migration: replace `nbq` imports / `@zelinqa/nbq`, `NBQClient` class names and
`NBQ_*` SDK environment variables with the documented Zelinqa equivalents.
Existing API keys, REST paths and wire fields do not change. No automatic
redirect from old packages.
