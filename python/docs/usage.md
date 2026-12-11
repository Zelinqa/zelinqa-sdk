# Python SDK guide

Detailed usage for the Zelinqa Python SDK. Start with the
[quickstart](https://github.com/Zelinqa/zelinqa-sdk/blob/main/python/README.md)
if you are integrating for the first time.

## Two clients, two keys

Use `session.answer("the actual reply")` after `session.next()` to avoid copying
technical IDs. Choices use `session.answer(choice_labels=["Exact label"])`.

Open questions require the person's actual `user_text`; the engine analyzes
that text. Closed and semi-open questions accept choices alone without a model
call. Semi-open choices may include `free_text`, which is analyzed. An explicit
`outcome="asked_no_answer"` or `outcome="refused"` needs no text or model call
for any type. These no-model paths assume no other text needs analysis.
`answer()` rejects an open answer without text locally, before any HTTP request.
Async handles offer the same methods with `await`. Persist the session ID in
your backend to resume after a restart; use one handle sequentially.


A Zelinqa key carries scopes. Studio recommends one key per job, so the SDK is
split the same way.

| Client | Scope | What it does |
|---|---|---|
| `ZelinqaClient` / `AsyncZelinqaClient` | `runtime` | drives conversations: sessions, next question, events, feedback |
| `ZelinqaConfigurationClient` / `AsyncZelinqaConfigurationClient` | `configuration:read`, `configuration:write`, `configuration:publish` | reads the question bank, edits the draft, publishes it |

```python
from zelinqa import ZelinqaClient, ZelinqaConfigurationClient

runtime = ZelinqaClient("YOUR_RUNTIME_KEY")             # scope runtime
studio = ZelinqaConfigurationClient("YOUR_CONFIG_KEY")  # management scopes
```

### Environment variables

| Variable | Used by | Default |
|---|---|---|
| `ZELINQA_API_KEY` | both clients | — |
| `ZELINQA_CONFIGURATION_API_KEY` | configuration client, before `ZELINQA_API_KEY` | — |
| `ZELINQA_BASE_URL` | both clients | `https://api.zelinqa.ai` |

```python
with ZelinqaClient() as client:          # api_key from ZELINQA_API_KEY
    ...
```

Both clients are context managers and expose `close()` (async: `aclose()`).
Their `repr()` and `str()` never contain the key.

### Constructor options

```python
ZelinqaClient(
    api_key=None,        # falls back to the environment
    base_url=None,       # absolute http(s), no credentials, no query
    timeout=30.0,        # seconds, per attempt
    max_retries=2,
    transport=None,      # an httpx transport, for tests
)
```

## Runtime: one conversation

### With a session handle (recommended)

`start_session()` returns a `Session` that remembers `state_version` for you.

```python
from zelinqa import ZelinqaClient

with ZelinqaClient() as client:
    session = client.start_session(client_reference="crm-lead-8842", max_turns=15)

    decision = session.next()                       # first turn, nothing asked yet
    candidate = decision.candidates[0]
    print(candidate.question_id, candidate.text, candidate.type)

    # …your agent asks the question, possibly reworded, and gets an answer…

    decision = session.next(
        previous_turn={
            "assistant_text": candidate.text,
            "user_text": "Un canapé contemporain pour le salon, nous avons un chat.",
        }
    )
    print(decision.progress.objective.effective_status, decision.turns_remaining)

    # A choice question: answer with the ids, no LLM call on that path.
    choice = decision.candidates[0]
    if choice.choices:
        decision = session.next(
            previous_turn={
                "question_id": choice.question_id,
                "structured_answer": {"choice_ids": [choice.choices[0].choice_id]},
            }
        )

    # Something the CRM already knows: no need to ask for it.
    state = session.apply_events(client_updates={"data": [{"id": "annual_budget", "value": 2500}]})
    print(state.targets["annual_budget"].status)     # confirmed

    # Messages exchanged outside Zelinqa.
    session.apply_events(
        context_update={"mode": "summary", "text": "Le visiteur emménage en mars."}
    )

    session.submit_feedback(result="success", label="achat", metadata={"order_id": "SO-99120"})
```

`Session` exposes `id`, `state_version`, `state`, `pending_decision`, and
`next()`, `answer()`, `apply_events()`, `set_attributes()`, `refresh()`,
`submit_feedback()`. See [Visitor attributes](#visitor-attributes).

`answer(user_text)` submits an open answer to the pending decision. For a choice
question, pass `choice_labels=["Exact displayed label"]` instead. The handle
resolves the decision, question and choice IDs; it rejects unknown or ambiguous
labels locally. For a semi-open choice with an additional explanation, pass
`free_text` alongside `choice_labels`. It then requests the next decision.
The exported `answer_turn(pending_decision, user_text="...")` builds only the
`previous_turn` payload and makes no HTTP call.

After a crash, read the session back — there is no resume token to keep:

```python
session = client.resume_session("ses_01J8Z")
assert session.pending_decision is not None          # the exact candidates, rehydrated
decision = session.next(previous_turn={"user_text": "…"})
```

A conflict is never hidden. If another worker moved the session, `next()` raises
`ZelinqaStateVersionConflictError` and the handle is left untouched: you decide
whether to replay, refresh, or give up.

```python
from zelinqa import ZelinqaStateVersionConflictError

try:
    session.next(previous_turn={"user_text": "…"})
except ZelinqaStateVersionConflictError as error:
    print(error.supplied_state_version, error.current_state_version)
    session.refresh()                                # explicit, on your terms
```

### With explicit `state_version`

If you keep the state yourself — a queue worker, a Lambda, a state machine —
call the client directly and pass the version you read.

```python
state = client.create_session(client_reference="crm-lead-8842")
version = state.versions.state_version               # 0

decision = client.next("ses_01J8Z", state_version=version)
version = decision.versions.state_version

state = client.apply_events(
    "ses_01J8Z",
    state_version=version,
    client_updates={"dimensions": [{"id": "so_livraison", "operation": "exclude"}]},
)
state = client.get_session("ses_01J8Z")
client.submit_feedback("ses_01J8Z", result="partial")
```

### Async

The async client has the same surface; `iter_questions` becomes an async
iterator.

```python
from zelinqa import AsyncZelinqaClient

async with AsyncZelinqaClient() as client:
    session = await client.start_session()
    decision = await session.next()
```

### Reading a decision

`next()` returns a `NextResponse`:

- `action == "ask"` → `decision_id` is set, `candidates` is non-empty, ranked, rank 1 first.
- `action == "stop"` → `decision_id` is `None`, `candidates` is empty and
  `stop_reason` says why:
  - `"max_turns_reached"`: the session reached `max_turns`. The turn that answered
    the last allowed question is recorded, the session status becomes `"stopped"`
    and every later `next()` returns the same stop without analysing the turn.
  - `"no_question_available"`: no identifiable question is left.
- `warnings` reports conditions that would justify stopping before `max_turns`
  (`objective_achieved`, `eligibility_exhausted_fallback`, `constraints_relaxed`)
  while still proposing the best question available. That decision is yours.
- `stop_reason`, `warnings`, `degraded_reasons` and the other enumerations the
  server emits accept values added by later API releases as plain strings: keep a
  default branch for values you do not know.
- A field added to a response by a later API release is kept: read it in
  `model_extra`. `model_dump()` includes it.
- `degraded` / `degraded_reasons` say the turn was understood in reduced mode —
  typically because no `user_text` was provided.

### Constraining one call

```python
decision = session.next(
    selection={
        "candidate_count": 2,
        "allowed_question_types": ["single_choice", "multiple_choice"],
        "dimensions": {"ids": ["so_besoin"], "mode": "restrict"},
    }
)
```

## Configuration: read, edit, publish

```python
from zelinqa import ZelinqaConfigurationClient

with ZelinqaConfigurationClient() as studio:
    published = studio.get_configuration()                     # configuration:read
    draft = studio.get_configuration(state="draft")            # needs read + write

    page = studio.list_questions(dimension_id="so_besoin", type="single_choice", limit=50)
    for question in studio.iter_questions(active=True):        # follows the cursor
        print(question.id, question.text)

    csv = studio.export_questions_csv()                        # raw text/csv
    events = studio.list_audit(limit=20)                       # configuration:publish
```

`SuccessInformation` carries the collected value's JSON Schema. The contract
calls that field `schema`, which collides with a `pydantic` attribute, so the
Python attribute is `json_schema` and the wire name stays `schema`.

```python
print(published.success_informations[0].json_schema)           # {"type": "number", "minimum": 0}
```

### Editing the draft, then publishing

Changes are applied atomically: either all of them land, or none does. Nothing
goes live until a publication has compiled.

```python
from zelinqa import ZelinqaConfigurationClient

with ZelinqaConfigurationClient() as studio:
    draft = studio.get_configuration(state="draft")

    applied = studio.apply_changes(
        [
            {
                "entity": "question",
                "operation": "create",
                "question": {
                    "id": "q_delivery_window",
                    "text": "À quelle période souhaitez-vous être livré ?",
                    "type": "single_choice",
                    "dimension_id": "so_livraison",
                    "active": True,
                    "choices": [
                        {"id": "choice_1m", "label": "Dans le mois", "maps_to_value": "dans_le_mois"},
                        {"id": "choice_3m", "label": "Dans les trois mois", "maps_to_value": "trois_mois"},
                    ],
                },
            },
            {
                "entity": "success_information",
                "operation": "create",
                "success_information": {
                    "id": "delivery_window",
                    "label": "Fenêtre de livraison souhaitée",
                    "primary_question_id": "q_delivery_window",
                    "schema": {"type": "string", "enum": ["dans_le_mois", "trois_mois"]},
                },
            },
        ],
        expected_draft_revision=draft.draft_revision,          # refuse to overwrite someone else
    )
    print(applied.applied, applied.draft_revision)

    queued = studio.publish(expected_draft_revision=applied.draft_revision)
    print(queued.compilation_id, queued.status)                # cmp_… queued

    status = studio.wait_for_compilation(queued.compilation_id, poll_interval=3, timeout=900)
    if status.status == "succeeded":
        print("now active:", status.configuration_version)
    else:
        print("failed:", status.error.code, status.error.message)
```

Compilation runs outside the HTTP request: a large corpus needs several LLM
batches. `publish()` returns as soon as the job is accepted, and the previous
compiled version stays readable so sessions already using it can finish.

`wait_for_compilation()` returns the terminal status — a failure is a normal
outcome, so inspect `status.error` rather than catching an exception. Only
running out of time raises `ZelinqaCompilationTimeoutError`. Typed models can be
passed instead of dicts:

```python
from zelinqa import QuestionChange, QuestionPatch

studio.apply_changes([QuestionChange(operation="update", question=QuestionPatch(id="q_style", active=False))])
```

On `create`, `id` is optional, for choices too: Zelinqa generates an identifier
and returns it in `created`, with the position of the operation in `changes`.
`id` stays required on `update` and `delete`. Reuse the same `idempotency_key`
to replay a batch: a new key creates new elements.

```python
applied = studio.apply_changes(
    [
        {
            "entity": "question",
            "operation": "create",
            "question": {
                "text": "Quel est votre budget ?",
                "type": "single_choice",
                "dimension_id": "so_budget",
                "choices": [{"label": "Moins de 1 000 €"}, {"label": "Plus de 1 000 €"}],
            },
        }
    ]
)
for element in applied.created or []:
    print(element.change_index, element.entity, element.id)
```

## Visitor attributes

An attribute is a characteristic of the visitor, such as a customer type, that
decides which questions are asked. Its values are the choice labels of its
linked question, a choice question. A question sorted under some values is
asked only to visitors whose value matches; a question sorted under none is
asked in all cases. A domain without attributes works exactly as before.

### In a conversation

Give the attributes your system already knows when the session starts, and
update them when you learn them later. Keys are attribute ids or names; values
are a choice label (or its `maps_to_value`) of the linked question, ignoring
case and extra spaces. A list of labels is accepted only when the linked
question is multiple choice.

```python
from zelinqa import ZelinqaClient

with ZelinqaClient() as client:
    # The CRM knows the customer type: the linked question is never asked.
    session = client.start_session(
        client_reference="crm-lead-8844",
        attributes={"Customer type": "Business"},
    )
    session.next()                                  # the first question

    # Learned later, outside the conversation: no turn is consumed.
    state = session.set_attributes({"customer_type": "Individual"})
    print(state.versions.state_version == session.state_version)
```

`set_attributes()` sends `client_updates.attributes` to `/events` with the
tracked `state_version`; the effect is that of an answer to the linked
question, and the pending decision is recomputed. To send attributes with a
turn, pass `client_updates={"attributes": {...}}` to `next()`. With explicit
versions, use `client.create_session(attributes=...)` and
`client.apply_events(session_id, state_version=..., client_updates={"attributes": {...}})`.

Every session state lists the attributes whose value is known, in
`state.attributes`: each `SessionAttribute` has `id`, `name`, `values` (the
choice labels of the linked question) and `source` (`client` when your system
gave the latest value, `inferred` when Zelinqa took it from the conversation).
`client.get_session(session_id).attributes` reads them back at any time.

An attribute the domain does not define raises `ZelinqaAttributeUnknownError`
(`details["known_attributes"]`); a value that matches no choice raises
`ZelinqaAttributeValueUnknownError` (`details["allowed_values"]`). Several
labels for a single-choice linked question, the same attribute given both by
id and by name, or an attribute also sent in `client_updates.data`, raise
`ZelinqaInvalidChoiceError`. Nothing is applied in any of
these cases.

An empty `attributes` mapping, `{}`, names no attribute: the SDK raises a
`ValueError` before any request.

### In the configuration

Attributes are created, updated and deleted with `apply_changes`, like the
other elements. Give an `id` when another change of the same batch refers to
the element; otherwise leave it out and read the generated one from `created`.

```python
from zelinqa import ZelinqaConfigurationClient

with ZelinqaConfigurationClient() as studio:
    applied = studio.apply_changes(
        [
            # Values: the choice labels of the linked question.
            {
                "entity": "attribute",
                "operation": "create",
                "attribute": {
                    "id": "customer_type",
                    "name": "Customer type",
                    "question_id": "q_customer_type",
                },
            },
            # Ask this question to business customers only.
            {
                "entity": "question",
                "operation": "update",
                "question": {
                    "id": "q_company_number",
                    "attribute_values": {"customer_type": ["Business"]},
                },
            },
            # No question yet: values typed by hand, id generated.
            {
                "entity": "attribute",
                "operation": "create",
                "attribute": {"name": "Channel", "values": ["Web", "Branch"]},
            },
        ]
    )
    for element in applied.created or []:
        print(element.change_index, element.entity)

    page = studio.list_questions(
        state="draft", attribute_id="customer_type", attribute_value="Business"
    )
    print([question.id for question in page.questions])
```

- An attribute with typed values receives its linked question at publication.
  `question_id=None` in an update detaches the linked question and keeps its
  labels as typed values; deleting an attribute removes it from every question.
- `required=False` stops asking the linked question first and lets the goal be
  reached without it (`True` by default). It needs a linked question.
- `attribute_values` on a question replaces its sorting for the listed attributes
  only; an empty list asks it in all cases for that attribute. On a dimension
  (a sub-goal), it reserves the dimension for those values.
- `get_configuration()` returns `attributes` (`None` when the domain defines
  none), and each question and dimension its `attribute_values`.
- `list_questions`, `iter_questions` and `export_questions_csv` accept
  `attribute_id`, `attribute_value` and `include_unassigned`. With
  `include_unassigned=True`, the list also keeps the questions asked in all
  cases: what a visitor with that value can be asked, as far as this attribute
  goes. `include_unassigned=True` without both other filters is refused with
  `ZelinqaConfigurationValidationError`. The CSV export has one column per
  attribute.

## Errors

Every exception the SDK raises derives from `ZelinqaError`, except the
`pydantic.ValidationError` of a request body (see below). The business envelope
`code` decides the type first; the HTTP status decides when the body is not a
V1 envelope.

| Raised | Status / code | Notable attributes |
|---|---|---|
| `ZelinqaAuthenticationError` | `401` (no `Authorization` header), or `403` with no envelope — invalid, revoked, expired, or missing the scope the gateway checks for that route | `status_code` |
| `ZelinqaInsufficientScopeError` | `403` `insufficient_scope` — the service-side check, today only `?state=draft` | `required_scopes`, `granted_scopes` |
| `ZelinqaUnknownSessionError` | `404` `unknown_session` | `details["session_id"]` |
| `ZelinqaUnknownConfigurationError` | `404` `unknown_configuration` | |
| `ZelinqaUnknownCompilationError` | `404` `unknown_compilation` | |
| `ZelinqaStateVersionConflictError` | `409` `state_version_conflict` | `supplied_state_version`, `current_state_version` |
| `ZelinqaIdempotencyKeyReusedError` | `409` `idempotency_key_reused` | `idempotency_key` |
| `ZelinqaCompilationInProgressError` | `409` `compilation_in_progress` | `compilation_id`, `status` |
| `ZelinqaCompiledArtifactUnavailableError` | `410` `compiled_artifact_unavailable` | |
| `ZelinqaInvalidPreviousTurnError` | `422` `invalid_previous_turn` | |
| `ZelinqaConstraintNoMatchError` | `422` `constraint_no_match` | |
| `ZelinqaInvalidChoiceError` | `422` `invalid_choice` | |
| `ZelinqaAttributeUnknownError` | `422` `attribute_unknown` | `details["known_attributes"]` |
| `ZelinqaAttributeValueUnknownError` | `422` `attribute_value_unknown` | `details["allowed_values"]` |
| `ZelinqaConfigurationValidationError` | `422` `configuration_validation_failed` | `issues: list[ConfigurationIssue]` |
| `ZelinqaRateLimitError` | `429` | `retry_after` |
| `ZelinqaIdempotencyContentionError` | `503` `idempotency_contention` | retried first, raised only when retries run out |
| `ZelinqaServerError` | other `5xx` | |
| `ZelinqaAPIError` | anything else | base of all of the above |
| `ZelinqaConnectionError` | network failure or timeout, after every retry | |
| `ZelinqaCompilationTimeoutError` | `wait_for_compilation` ran out of time | `compilation_id`, `timeout` |
| `ZelinqaUsageError` | refused by the SDK before any request: an answer without the text it needs, an unknown choice label, a `poll_interval` or `timeout` not greater than zero, an empty key or identifier | also a `ValueError` |

Request bodies are checked by their pydantic models before they are sent. A
malformed body — a wrong type, a missing required field, an unknown field or
value, an empty value such as `attributes={}` — raises
`pydantic.ValidationError`, which is also a `ValueError`. Lengths, numbers of
items and numeric ranges are left to the API, which answers `422`
(`ZelinqaValidationError`). `except ValueError` catches both local refusals:

```python
try:
    decision = session.answer(reply)
except ValueError as error:  # ZelinqaUsageError or pydantic.ValidationError
    print("not sent:", error)
```

`ZelinqaAPIError` always carries `status_code`, `code`, `message`, `request_id`,
`details` and `retry_after`. `str(error)` reads
`"<code or status>: <message> (request_id=…)"` — quote the `request_id` when
you contact Zelinqa support.

Note that a `403` from the gateway is deliberately not split further: the
gateway answers the same opaque body for a revoked key and for a key missing a
route's scope, so the SDK does not pretend to know which it was.

```python
from zelinqa import ZelinqaAPIError, ZelinqaConfigurationValidationError

try:
    studio.publish()
except ZelinqaConfigurationValidationError as error:
    for issue in error.issues:
        print(issue.code, issue.entity, issue.entity_id, issue.message)
except ZelinqaAPIError as error:
    print(error.status_code, error.code, error.request_id)
```

`ConfigurationIssue.code` is a plain string on purpose: the contract does not
freeze that catalogue. Display `message`, and never assume you know every code.

## Retries and idempotency

Every mutation sends an `Idempotency-Key`. If you do not supply one, the SDK
generates a UUID v4 **once per logical call** and reuses it across that call's
retries — a retry can therefore never double a turn, an outcome, a feedback or
a publication. Supply your own when you want the replay to be idempotent across
processes too:

```python
session.next(previous_turn={"user_text": "…"}, idempotency_key=f"next-{session.id}-turn-4")
```

Same key and same body replays the original response. Same key with a different
body raises `ZelinqaIdempotencyKeyReusedError`.

Retried, up to `max_retries` (default 2), with exponential backoff (0.5 s, 1 s,
2 s… capped at 10 s, jittered): connection errors and timeouts, `429`, `500`,
`502`, `503`, `504`, and the `idempotency_contention` envelope. `Retry-After`
(seconds or HTTP date) and `details.retry_after_seconds` win over the backoff,
clamped to 30 s. `GET` requests are retried the same way. `400`, `401`, `403`,
`404`, `409`, `410` and `422` are never retried.

A request whose connection the server closed before sending any response — as
when it closes a pooled connection the client was about to reuse — is sent
again once, at once, on a new connection. That extra attempt happens even with
`max_retries=0` and does not count against `max_retries`; it is safe because a
`GET` only reads and a mutation carries the same `Idempotency-Key` on every
attempt.

`timeout` applies per attempt, so the worst case is roughly
`timeout × (max_retries + 2)` plus the backoff. Opening a connection is bounded by 5 s, or by `timeout` when it is shorter, so
an unreachable host fails each attempt after 5 s instead of after `timeout`.

A client reuses its connections: an idle one stays in the pool for 50 s, instead
of httpx's default 5 s, so a conversation that calls the API every few seconds
does not open a new connection, with a new TLS handshake, for each call. If the
server closed it meanwhile, the extra attempt above sends the request again.
Keep one client for the life of your process rather than one per request.

## Security

**These clients belong in a backend.** A Zelinqa key is restricted to its
configured domain and scopes. Never ship one to a browser,
a mobile app or any client you do not control; proxy Zelinqa through your own
service instead.

- The key lives in the `httpx` client and nowhere else: no exception, message,
  `repr`, log line or returned value contains it.
- Use separate keys per scope. A runtime key must not be able to publish.
- The tenant and domain are derived from the API key, not supplied by the client.
- `initial_history` is consumed once in memory to build the initial state. It
  is never persisted, never logged, never returned.
- Keep keys out of the repository. `.env*` and `*.local` are git-ignored.
