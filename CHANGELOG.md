# Changelog

## 1.1.0 — 2026-12-10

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
  `QuestionPatch.choices` validates a mapping as a bounded
  `ConfiguredChoiceInput`, like the other request models; a `ConfiguredChoice`
  read from the configuration is still accepted, and the field is typed as a
  `Sequence` so that a `list[ConfiguredChoice]` still type-checks.
- TypeScript: new exported types `ConfiguredChoiceInput` and
  `ConfigurationCreatedElement`; `ConfigurationChangesResponse.created` is
  optional.
- Guides: creating without ids and reading `created`; the error tables list
  the two attribute errors.
- API contract snapshot synchronized with the current V1 contract, TypeScript
  types regenerated. The contract adds visitor attributes: characteristics of
  the visitor, such as a customer type, that decide which questions are asked.
  Every new field is optional, and a domain without attributes reads exactly as
  before.
- Python: models for the new schemas, `ConfiguredAttribute`, `AttributeChange`
  and `AttributePatch`, plus the `AttributeValue`, `AttributeValues`,
  `VisitorAttributeChoice` and `VisitorAttributes` aliases.
  `ConfigurationResponse.attributes`, `ConfiguredQuestion.attribute_values` and
  `Dimension.attribute_values` default to `None`. The request models
  `SessionCreateRequest`, `ClientUpdates`, `QuestionPatch` and `DimensionPatch`
  accept the new optional fields, with their contract bounds, and
  `ConfigurationChange` includes `AttributeChange`. An explicit
  `question_id=None` in an attribute change is sent as `null`.
- TypeScript: new exported types `AttributeChange`, `AttributeValue`,
  `AttributeValues`, `ConfiguredAttribute`, `VisitorAttributeChoice` and
  `VisitorAttributes`.
- Errors: the new codes `attribute_unknown` and `attribute_value_unknown` raise
  `ZelinqaAttributeUnknownError` and `ZelinqaAttributeValueUnknownError`, both
  subclasses of `ZelinqaValidationError`.
- Enumerations: `"attribute"` is added to `ConfigurationAuditResourceType` and to
  the `ConfigurationIssue` entity.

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
