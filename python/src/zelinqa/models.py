"""Pydantic models for the Zelinqa API V1.

One class per named schema of ``openapi/nbq-v1.openapi.yaml``, with the same
name. Enumerations are exposed as ``Literal`` type aliases.

Request models are strict (``extra="forbid"``) about the structure of a body:
types, required fields, enumerations, fields that exclude each other, and the
values that cannot be empty. A malformed body is refused before the network
call. They carry no length, count or numeric limit the API may relax: the API
judges those, so raising one never waits for a new SDK release. Response models
are forward compatible (``extra="allow"``) and carry no limit either: a future
server field must never turn a valid response into an error. Such a field is
kept in ``model_extra`` and included by ``model_dump()``.

Enumerations that only the server emits are open: their alias is
``Literal[<documented values>] | str``, so a value added by a later API release
is accepted as a plain string instead of failing validation. Compare them with
the documented values and keep a default branch for unknown ones. Enumerations
a client can send stay closed, as does ``NextAction``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any, Literal, TypeAlias

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    SerializerFunctionWrapHandler,
    StrictBool,
    Tag,
    WrapSerializer,
    model_validator,
)

# --------------------------------------------------------------------- enums
#
# Closed: sent by clients, or structural to the response.

Role: TypeAlias = Literal["user", "assistant"]
QuestionType: TypeAlias = Literal["open", "single_choice", "multiple_choice", "semi_open"]
QuestionSelectionMode: TypeAlias = Literal["single", "multiple"]
QuestionSource: TypeAlias = Literal["user", "llm_generated"]
QuestionOutcome: TypeAlias = Literal["asked_answered", "asked_no_answer", "refused"]
ObjectiveOverrideValue: TypeAlias = Literal["achieved", "not_achieved"]
DimensionSelectionMode: TypeAlias = Literal["restrict", "prefer"]
NextAction: TypeAlias = Literal["ask", "stop"]
CompletionRole: TypeAlias = Literal["blocking", "contributing", "optional"]
QualificationLevel: TypeAlias = Literal["essential", "balanced", "deep"]
FeedbackResult: TypeAlias = Literal["success", "partial", "failure"]
ChangeOperation: TypeAlias = Literal["create", "update", "delete"]

# Open: emitted only by the server. A value added by a later API release is
# accepted as a plain string.

OutcomeSource: TypeAlias = Literal["client", "inferred"] | str
DimensionOverrideValue: TypeAlias = Literal["achieved", "not_achieved", "excluded"] | str
SessionStatus: TypeAlias = Literal["active", "completed", "stopped"] | str
#: Why ``/next`` answered ``action: stop``. ``max_turns_reached``: the session
#: reached ``max_turns``; every later ``/next`` returns the same stop.
#: ``no_question_available``: no identifiable question is left.
StopReason: TypeAlias = Literal["no_question_available", "max_turns_reached"] | str
SelectionWarning: TypeAlias = (
    Literal[
        "objective_achieved",
        "eligibility_exhausted_fallback",
        "constraints_relaxed",
    ]
    | str
)
DegradedReason: TypeAlias = (
    Literal[
        "missing_user_text",
        "summary_only_context",
        "semantic_service_unavailable",
        "unresolved_previous_turn",
    ]
    | str
)
TargetKind: TypeAlias = Literal["data", "exploration"] | str
TargetStatus: TypeAlias = Literal["tentative", "confirmed", "conflicted", "not_applicable"] | str
ProgressStatus: TypeAlias = Literal["not_started", "in_progress", "covered", "blocked"] | str
DimensionEffectiveStatus: TypeAlias = (
    Literal["not_started", "in_progress", "covered", "blocked", "excluded"] | str
)
ConfigurationState: TypeAlias = Literal["published", "draft"] | str
ConfigurationAuditResourceType: TypeAlias = (
    Literal[
        "objective",
        "dimension",
        "success_information",
        "question",
        "attribute",
        "configuration",
        "api_key",
        "domain",
    ]
    | str
)
AuditActorType: TypeAlias = Literal["api_key", "cognito_user"] | str
AuditOrigin: TypeAlias = Literal["public_api", "studio_jwt"] | str
CompilationStatusValue: TypeAlias = Literal["queued", "running", "succeeded", "failed"] | str
CompilationErrorCode: TypeAlias = (
    Literal["validation_failed", "llm_unavailable", "timeout", "internal_error"] | str
)
ConfigurationCreatedEntity: TypeAlias = (
    Literal["dimension", "question", "success_information", "attribute"] | str
)
ConfigurationIssueEntity: TypeAlias = (
    Literal["objective", "dimension", "success_information", "question", "attribute"] | str
)
ErrorCode: TypeAlias = (
    Literal[
        "unauthorized",
        "insufficient_scope",
        "idempotency_contention",
        "state_version_conflict",
        "idempotency_key_reused",
        "unknown_session",
        "invalid_previous_turn",
        "constraint_no_match",
        "invalid_choice",
        "compiled_artifact_unavailable",
        "configuration_validation_failed",
        "compilation_in_progress",
        "unknown_configuration",
        "unknown_compilation",
        "attribute_unknown",
        "attribute_value_unknown",
    ]
    | str
)

#: A value a client may set on a success information. Never an object: the
#: extraction pipeline could neither produce nor repair one.
DataValue: TypeAlias = bool | int | float | str | list[bool | int | float | str]

#: Short correlation facts attached to a feedback. Never conversational content.
MetadataValue: TypeAlias = str | int | float | bool | None

#: Identifier of an attribute, as sent in a change or in ``attribute_values``.
_AttributeId: TypeAlias = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]

#: One value of an attribute: a label, unique within its attribute ignoring case.
#: ``|`` is reserved as the separator of the CSV export.
AttributeValue: TypeAlias = Annotated[str, Field(min_length=1, pattern=r"^[^|]+$")]

#: Attribute id → values. On a question, the values for which it is asked; on a
#: dimension, the values it is reserved to. In a change, only the listed
#: attributes are replaced, and an empty list removes the sorting for that one.
AttributeValues: TypeAlias = dict[_AttributeId, list[AttributeValue]]

#: A choice of an attribute's linked question: its label or its ``maps_to_value``.
VisitorAttributeChoice: TypeAlias = Annotated[str, Field(min_length=1)]

#: Attribute values the calling system already knows, keyed by attribute id or
#: name. A list is accepted only when the linked question is multiple choice.
#: At least one attribute: an empty mapping is refused before it is sent.
VisitorAttributes: TypeAlias = Annotated[
    dict[
        Annotated[str, Field(min_length=1)],
        VisitorAttributeChoice | Annotated[list[VisitorAttributeChoice], Field(min_length=1)],
    ],
    Field(min_length=1),
]


class ZelinqaRequestModel(BaseModel):
    """Base class of every request body model: strict about structure, not limits."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ZelinqaResponseModel(BaseModel):
    """Base class of every response model: forward compatible.

    A field added by a later API release is kept: it is readable in
    ``model_extra`` and included by ``model_dump()``.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)


# ------------------------------------------------------------------ sessions


class StructuredAnswer(ZelinqaRequestModel):
    """Answer to a choice question, mapped deterministically without any LLM."""

    choice_ids: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    free_text: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _unique_choice_ids(self) -> StructuredAnswer:
        if len(set(self.choice_ids)) != len(self.choice_ids):
            raise ValueError("choice_ids must be unique")
        return self


class InitialHistoryItem(ZelinqaRequestModel):
    """One message of a conversation started outside Zelinqa."""

    role: Role
    message_id: str | None = Field(default=None, min_length=1)
    question_id: str | None = Field(default=None, min_length=1)
    text: str | None = Field(default=None, min_length=1)
    structured_answer: StructuredAnswer | None = None
    occurred_at: datetime | None = None

    @model_validator(mode="after")
    def _text_or_structured_answer(self) -> InitialHistoryItem:
        if self.text is None and self.structured_answer is None:
            raise ValueError("provide text or structured_answer")
        return self


class SessionCreateRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/sessions``."""

    client_reference: str | None = Field(default=None, min_length=1)
    max_turns: int | None = None
    initial_history: list[InitialHistoryItem] | None = None
    attributes: VisitorAttributes | None = None


class PreviousTurn(ZelinqaRequestModel):
    """Observation of the last exchange. Every identifier is an optional hint."""

    decision_id: str | None = Field(default=None, min_length=1)
    question_id: str | None = Field(default=None, min_length=1)
    outcome: QuestionOutcome | None = None
    assistant_text: str | None = Field(default=None, min_length=1)
    user_text: str | None = Field(default=None, min_length=1)
    structured_answer: StructuredAnswer | None = None
    message_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _at_least_one_field(self) -> PreviousTurn:
        if not self.model_dump(exclude_none=True):
            raise ValueError("previous_turn must carry at least one field")
        return self


class ConversationSummary(ZelinqaRequestModel):
    """Compact summary of what happened since the last Zelinqa call."""

    mode: Literal["summary"] = "summary"
    text: str = Field(min_length=1)


class ConversationMessage(ZelinqaRequestModel):
    """One message of a context delta."""

    role: Role
    message_id: str | None = Field(default=None, min_length=1)
    question_id: str | None = Field(default=None, min_length=1)
    text: str | None = Field(default=None, min_length=1)
    structured_answer: StructuredAnswer | None = None
    occurred_at: datetime | None = None

    @model_validator(mode="after")
    def _text_or_structured_answer(self) -> ConversationMessage:
        if self.text is None and self.structured_answer is None:
            raise ValueError("provide text or structured_answer")
        return self


class ConversationMessageDelta(ZelinqaRequestModel):
    """Ordered delta of the messages Zelinqa has not seen yet."""

    mode: Literal["messages"] = "messages"
    messages: list[ConversationMessage] = Field(min_length=1)


#: Context that appeared since the last Zelinqa call: a summary or a message delta.
ContextUpdate: TypeAlias = Annotated[
    ConversationSummary | ConversationMessageDelta,
    Field(discriminator="mode"),
]


class SetDataUpdate(ZelinqaRequestModel):
    """Confirm a success information value already known by the caller."""

    id: str = Field(min_length=1)
    operation: Literal["set"] = "set"
    value: DataValue


class UnsetDataUpdate(ZelinqaRequestModel):
    """Drop the current value of a success information."""

    id: str = Field(min_length=1)
    operation: Literal["unset"]


class NotApplicableDataUpdate(ZelinqaRequestModel):
    """Satisfy a success information without giving it a value."""

    id: str = Field(min_length=1)
    operation: Literal["not_applicable"]


#: A data update: ``set``, ``unset`` or ``not_applicable``.
DataClientUpdate: TypeAlias = SetDataUpdate | UnsetDataUpdate | NotApplicableDataUpdate


class SetDimensionOverride(ZelinqaRequestModel):
    """Force a dimension to achieved or prevent an early completion."""

    id: str = Field(min_length=1)
    operation: Literal["set"] = "set"
    status: ObjectiveOverrideValue


class ExcludeDimensionOverride(ZelinqaRequestModel):
    """Remove a dimension from selection and from the objective progress."""

    id: str = Field(min_length=1)
    operation: Literal["exclude"] = "exclude"


class ClearDimensionOverride(ZelinqaRequestModel):
    """Drop a previously set dimension override."""

    id: str = Field(min_length=1)
    operation: Literal["clear"] = "clear"


#: A dimension override: ``set``, ``exclude`` or ``clear``.
DimensionOverrideUpdate: TypeAlias = Annotated[
    SetDimensionOverride | ExcludeDimensionOverride | ClearDimensionOverride,
    Field(discriminator="operation"),
]


class SetObjectiveOverride(ZelinqaRequestModel):
    """Force the objective status."""

    operation: Literal["set"] = "set"
    status: ObjectiveOverrideValue


class ClearObjectiveOverride(ZelinqaRequestModel):
    """Drop a previously set objective override."""

    operation: Literal["clear"] = "clear"


#: An objective override: ``set`` or ``clear``.
ObjectiveOverrideUpdate: TypeAlias = Annotated[
    SetObjectiveOverride | ClearObjectiveOverride,
    Field(discriminator="operation"),
]


class ClientUpdates(ZelinqaRequestModel):
    """Explicit updates from the calling system. They win over inference."""

    data: list[DataClientUpdate] | None = None
    dimensions: list[DimensionOverrideUpdate] | None = None
    objective: ObjectiveOverrideUpdate | None = None
    attributes: VisitorAttributes | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> ClientUpdates:
        if (
            self.data is None
            and self.dimensions is None
            and self.objective is None
            and self.attributes is None
        ):
            raise ValueError("client_updates must carry at least one field")
        return self


class DimensionSelection(ZelinqaRequestModel):
    """Restrict or prefer a set of dimensions for this call only."""

    ids: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    mode: DimensionSelectionMode


class SelectionOptions(ZelinqaRequestModel):
    """Selection constraints applied before the ranking, for this call only."""

    candidate_count: int | None = None
    dimensions: DimensionSelection | None = None
    allowed_question_types: list[QuestionType] | None = Field(default=None, min_length=1)
    required_target_ids: list[Annotated[str, Field(min_length=1)]] | None = Field(
        default=None, min_length=1
    )
    excluded_question_ids: list[Annotated[str, Field(min_length=1)]] | None = Field(default=None)


class NextRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/sessions/{session_id}/next``."""

    state_version: int = Field(ge=0)
    previous_turn: PreviousTurn | None = None
    context_update: ContextUpdate | None = None
    client_updates: ClientUpdates | None = None
    selection: SelectionOptions | None = None


class SessionEventsRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/sessions/{session_id}/events``."""

    state_version: int = Field(ge=0)
    context_update: ContextUpdate | None = None
    client_updates: ClientUpdates | None = None

    @model_validator(mode="after")
    def _context_or_client_updates(self) -> SessionEventsRequest:
        if self.context_update is None and self.client_updates is None:
            raise ValueError("provide context_update or client_updates")
        return self


class FeedbackRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/sessions/{session_id}/feedback``."""

    result: FeedbackResult
    label: str | None = Field(default=None, min_length=1)
    metadata: dict[str, MetadataValue] | None = None


class FeedbackResponse(ZelinqaResponseModel):
    """Acknowledgement of a recorded conversation outcome."""

    request_id: str
    session_id: str
    feedback_id: str
    recorded_at: datetime


class CandidateChoice(ZelinqaResponseModel):
    """One published choice of a proposed question."""

    choice_id: str
    label: str


class Candidate(ZelinqaResponseModel):
    """A proposed question. ``rank`` 1 is the most relevant."""

    rank: int
    question_id: str
    text: str
    type: QuestionType
    choices: list[CandidateChoice]
    target_ids: list[str]
    selection_mode: QuestionSelectionMode | None = None


class VersionInfo(ZelinqaResponseModel):
    """Versions carried by every session response."""

    state_version: int
    engine_version: str
    api_version: str


class ObjectiveClientOverrideView(ZelinqaResponseModel):
    """Objective override currently applied by the client."""

    status: ObjectiveOverrideValue
    updated_at: datetime | None = None


class DimensionClientOverrideView(ZelinqaResponseModel):
    """Dimension override currently applied by the client."""

    status: DimensionOverrideValue
    updated_at: datetime | None = None


class ObjectiveProgress(ZelinqaResponseModel):
    """Objective progress, before and after the client override."""

    computed_status: ProgressStatus
    progress: float
    client_override: ObjectiveClientOverrideView | None
    effective_status: ProgressStatus


class DimensionProgress(ZelinqaResponseModel):
    """Dimension progress, before and after the client override."""

    id: str
    order_position: int
    completion_role: CompletionRole
    computed_status: ProgressStatus
    progress: float
    client_override: DimensionClientOverrideView | None
    effective_status: DimensionEffectiveStatus


class ProgressView(ZelinqaResponseModel):
    """Objective and dimension progress of a session."""

    objective: ObjectiveProgress
    dimensions: list[DimensionProgress]


class NextResponse(ZelinqaResponseModel):
    """Result of ``POST /v1/sessions/{session_id}/next``.

    ``action: ask`` implies a non-null ``decision_id``, a null ``stop_reason``
    and at least one candidate. ``action: stop`` implies the opposite.

    ``stop_reason`` says why the conversation stops. ``max_turns_reached``: the
    session reached ``max_turns``; the turn that answered the last allowed
    question is recorded, the session becomes ``stopped`` and every later call
    returns the same stop. ``no_question_available``: no identifiable question
    is left. ``warnings`` never stop the conversation by themselves.
    """

    request_id: str
    session_id: str
    decision_id: str | None
    action: NextAction
    stop_reason: StopReason | None
    candidates: list[Candidate]
    progress: ProgressView
    turn_count: int
    turns_remaining: int
    warnings: list[SelectionWarning]
    degraded: bool
    degraded_reasons: list[DegradedReason]
    versions: VersionInfo


class QuestionOutcomeRecord(ZelinqaResponseModel):
    """Outcome of a question that was actually asked."""

    question_id: str
    decision_id: str | None
    outcome: QuestionOutcome
    source: OutcomeSource
    message_id: str | None = None
    occurred_at: datetime | None = None


class PublicQuestionState(ZelinqaResponseModel):
    """Everything the session knows about the questions already asked."""

    outcomes: list[QuestionOutcomeRecord]


class PublicTargetState(ZelinqaResponseModel):
    """Public view of a target. ``coverage`` measures progress, never success."""

    kind: TargetKind
    status: TargetStatus | None = None
    value: Any = None
    coverage: float


class PendingDecisionView(ZelinqaResponseModel):
    """A decision proposed and not resolved yet, with rehydrated candidates."""

    decision_id: str
    candidates: list[Candidate]


class SessionAttribute(ZelinqaResponseModel):
    """A visitor attribute whose value is known, for example ``Customer type: Business``."""

    id: str
    name: str
    #: Choice labels of the linked question, the vocabulary ``attributes`` accepts
    #: as input. One item for a single-choice question.
    values: list[str]
    #: ``client`` when the latest value came from the calling system, ``inferred``
    #: when Zelinqa took it from the conversation.
    source: OutcomeSource


class SessionStateResponse(ZelinqaResponseModel):
    """Full resumable state of a session."""

    request_id: str
    session_id: str
    client_reference: str | None
    status: SessionStatus
    turn_count: int
    max_turns: int
    turns_remaining: int
    question_state: PublicQuestionState
    targets: dict[str, PublicTargetState]
    progress: ProgressView
    #: Visitor attributes whose value is known, in configuration order. Empty
    #: when none is known, and when the API predates this field.
    attributes: list[SessionAttribute] = Field(default_factory=list)
    pending_decision: PendingDecisionView | None
    degraded: bool
    versions: VersionInfo


# ------------------------------------------------------------- configuration


class Objective(ZelinqaResponseModel):
    """The single objective of a domain."""

    name: str
    description: str | None = None
    qualification_level: QualificationLevel
    max_turns: int
    candidates_per_call: int
    order_strength: float


class Dimension(ZelinqaResponseModel):
    """One ordered step of the objective.

    ``attribute_values`` maps an attribute id to the values the dimension is
    reserved to. It is ``None`` when the dimension is reserved to no value.
    """

    id: str
    name: str
    order_position: int
    completion_role: CompletionRole
    attribute_values: dict[str, list[str]] | None = None


class SuccessInformation(ZelinqaResponseModel):
    """A concrete datum whose collection lets the objective be declared met.

    The contract calls the JSON Schema field ``schema``; that name shadows a
    ``BaseModel`` attribute, so the attribute is ``json_schema`` and the wire
    name stays ``schema``.
    """

    id: str
    label: str
    json_schema: dict[str, Any] = Field(alias="schema")
    primary_question_id: str


class ConfiguredChoice(ZelinqaResponseModel):
    """A configured choice, as read from the configuration."""

    id: str
    label: str
    maps_to_value: Any = None


class ConfiguredChoiceInput(ZelinqaRequestModel):
    """A choice sent in a ``question`` change.

    Without ``id``, the choice keeps the id of the choice with the same label in
    the updated question, or Zelinqa generates one. Send the ``id`` to rename a
    choice.
    """

    id: str | None = Field(default=None, min_length=1)
    label: str = Field(min_length=1)
    maps_to_value: Any = None


def _choice_kind(value: Any) -> str:
    return "read" if isinstance(value, ConfiguredChoice) else "input"


def _documented_choice_fields(
    choice: ConfiguredChoice, handler: SerializerFunctionWrapHandler
) -> Any:
    """Drop the fields a later API release added: change schemas refuse them."""

    dumped = handler(choice)
    return {key: value for key, value in dumped.items() if key in ConfiguredChoice.model_fields}


#: A choice of a ``question`` change. A mapping is validated as a
#: :class:`ConfiguredChoiceInput`; a :class:`ConfiguredChoice` read from the
#: configuration is sent back as is, with its documented fields only.
_ChoiceInput: TypeAlias = Annotated[
    Annotated[ConfiguredChoiceInput, Tag("input")]
    | Annotated[ConfiguredChoice, Tag("read"), WrapSerializer(_documented_choice_fields)],
    Discriminator(_choice_kind),
]


class ConfiguredQuestion(ZelinqaResponseModel):
    """A question of the corpus, as configured in Zelinqa Studio.

    ``attribute_values`` maps an attribute id to the values for which the
    question is asked. It is ``None`` when the question is sorted under no
    attribute: it is then asked in all cases.
    """

    id: str
    text: str
    type: QuestionType
    selection_mode: QuestionSelectionMode | None
    source: QuestionSource
    choices: list[ConfiguredChoice]
    dimension_id: str
    active: bool
    attribute_values: dict[str, list[str]] | None = None


class ConfiguredAttribute(ZelinqaResponseModel):
    """A visitor characteristic that decides which questions are asked.

    Its ``values`` are the choice labels of the linked choice question
    (``question_id``), or values typed by hand while ``question_id`` is ``None``.

    ``required`` is ``True`` by default: the linked question is asked first and
    the goal waits for its answer. When ``False``, it is asked only when useful
    and the conversation can reach the goal without it.
    """

    id: str
    name: str
    question_id: str | None
    values: list[str]
    required: bool = True


class DomainMetadata(ZelinqaResponseModel):
    """Current domain name, independent of the versioned objective."""

    name: str


class ConfigurationResponse(ZelinqaResponseModel):
    """The objects configured in Zelinqa Studio.

    ``attributes`` is ``None`` when the domain defines no attribute.
    """

    request_id: str
    state: ConfigurationState
    configuration_version: str | None = None
    draft_revision: int | None = None
    published_at: datetime | None = None
    domain: DomainMetadata
    objective: Objective
    dimensions: list[Dimension]
    success_informations: list[SuccessInformation]
    questions: list[ConfiguredQuestion]
    attributes: list[ConfiguredAttribute] | None = None


class QuestionListResponse(ZelinqaResponseModel):
    """One cursor page of the question corpus."""

    request_id: str
    state: ConfigurationState
    questions: list[ConfiguredQuestion]
    next_cursor: str | None
    total: int | None = None


class ConfigurationAuditActor(ZelinqaResponseModel):
    """Who performed a configuration action. Never a plaintext API key."""

    type: AuditActorType
    id: str


class ConfigurationAuditResource(ZelinqaResponseModel):
    """Which resource a configuration action touched."""

    type: ConfigurationAuditResourceType
    id: str


class ConfigurationAuditDiff(ZelinqaResponseModel):
    """Sanitised structural diff. Editorial free text is never copied here."""

    before: dict[str, Any] | None
    after: dict[str, Any] | None


class ConfigurationAuditEvent(ZelinqaResponseModel):
    """One append-only configuration audit entry."""

    id: str
    occurred_at: datetime
    action: str
    origin: AuditOrigin
    actor: ConfigurationAuditActor
    scopes: list[str]
    request_id: str
    resource: ConfigurationAuditResource
    diff: ConfigurationAuditDiff
    details: dict[str, Any]


class ConfigurationAuditPage(ZelinqaResponseModel):
    """One cursor page of the configuration audit log."""

    request_id: str
    events: list[ConfigurationAuditEvent]
    next_cursor: str | None


class ConfigurationIssue(ZelinqaResponseModel):
    """A configuration anomaly, ready to be displayed as-is.

    ``code`` is a free string on purpose: the contract does not freeze the
    catalogue, so a client must display ``message`` and never assume it knows
    every code.
    """

    code: str
    message: str
    entity: ConfigurationIssueEntity | None = None
    entity_id: str | None = None
    change_index: int | None = None


def _require_id_unless_create(operation: str, element_id: str | None, field: str) -> None:
    if operation != "create" and element_id is None:
        raise ValueError(f"{field}.id is required to {operation} an element")


class ObjectivePatch(ZelinqaRequestModel):
    """Fields of the objective an ``objective`` change may update."""

    name: str | None = Field(default=None, min_length=1)
    description: str | None = None
    qualification_level: QualificationLevel | None = None
    max_turns: int | None = None
    candidates_per_call: int | None = None
    order_strength: float | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> ObjectivePatch:
        if not self.model_dump(exclude_none=True):
            raise ValueError("objective must carry at least one field")
        return self


class ObjectiveChange(ZelinqaRequestModel):
    """Update the objective. It can be neither created nor deleted."""

    entity: Literal["objective"] = "objective"
    operation: Literal["update"] = "update"
    objective: ObjectivePatch


class DimensionPatch(ZelinqaRequestModel):
    """Fields of a dimension a ``dimension`` change carries.

    ``id`` is optional on ``create``: Zelinqa then generates an identifier and
    returns it in :attr:`ConfigurationChangesResponse.created`. It is required
    on ``update`` and ``delete``, and never changes after creation.
    """

    id: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1)
    order_position: int | None = Field(default=None, ge=0)
    completion_role: CompletionRole | None = None
    attribute_values: AttributeValues | None = None


class DimensionChange(ZelinqaRequestModel):
    """Create, update or delete a dimension."""

    entity: Literal["dimension"] = "dimension"
    operation: ChangeOperation
    dimension: DimensionPatch

    @model_validator(mode="after")
    def _id_unless_create(self) -> DimensionChange:
        _require_id_unless_create(self.operation, self.dimension.id, "dimension")
        return self


class SuccessInformationPatch(ZelinqaRequestModel):
    """Fields of a success information a change carries.

    ``json_schema`` is serialised as ``schema``, like
    :class:`SuccessInformation`.

    ``id`` is optional on ``create``: Zelinqa then generates an identifier and
    returns it in :attr:`ConfigurationChangesResponse.created`. It is required
    on ``update`` and ``delete``, and never changes after creation.
    """

    id: str | None = Field(default=None, min_length=1)
    label: str | None = Field(default=None, min_length=1)
    json_schema: dict[str, Any] | None = Field(default=None, alias="schema")
    primary_question_id: str | None = Field(default=None, min_length=1)


class SuccessInformationChange(ZelinqaRequestModel):
    """Create, update or delete a success information."""

    entity: Literal["success_information"] = "success_information"
    operation: ChangeOperation
    success_information: SuccessInformationPatch

    @model_validator(mode="after")
    def _id_unless_create(self) -> SuccessInformationChange:
        _require_id_unless_create(
            self.operation, self.success_information.id, "success_information"
        )
        return self


class QuestionPatch(ZelinqaRequestModel):
    """Fields of a question a ``question`` change carries.

    ``id`` is optional on ``create``: Zelinqa then generates an identifier and
    returns it in :attr:`ConfigurationChangesResponse.created`. It is required
    on ``update`` and ``delete``, and never changes after creation.

    ``choices`` takes :class:`ConfiguredChoiceInput` values, whose ``id`` is
    optional too. A :class:`ConfiguredChoice` read from the configuration is
    accepted as is.
    """

    id: str | None = Field(default=None, min_length=1)
    text: str | None = Field(default=None, min_length=1)
    type: QuestionType | None = None
    selection_mode: QuestionSelectionMode | None = None
    source: QuestionSource | None = None
    choices: Sequence[_ChoiceInput] | None = None
    dimension_id: str | None = Field(default=None, min_length=1)
    active: bool | None = None
    attribute_values: AttributeValues | None = None


class QuestionChange(ZelinqaRequestModel):
    """Create, update or delete a question."""

    entity: Literal["question"] = "question"
    operation: ChangeOperation
    question: QuestionPatch

    @model_validator(mode="after")
    def _id_unless_create(self) -> QuestionChange:
        _require_id_unless_create(self.operation, self.question.id, "question")
        return self


class AttributePatch(ZelinqaRequestModel):
    """Fields of an attribute an ``attribute`` change carries.

    Link a choice question with ``question_id``: its choice labels become the
    values. Type ``values`` by hand only while no question is linked. Sending
    ``question_id=None`` explicitly detaches the linked question and keeps its
    labels as typed values.

    ``required=False`` stops asking the linked question first and lets the
    goal be reached without it. It needs a linked question. Omitted, it is
    ``True`` on ``create`` and unchanged on ``update``.

    ``id`` is optional on ``create``: Zelinqa then generates an identifier and
    returns it in :attr:`ConfigurationChangesResponse.created`. It is required
    on ``update`` and ``delete``, and never changes after creation.
    """

    id: _AttributeId | None = None
    name: str | None = Field(default=None, min_length=1)
    question_id: str | None = Field(default=None, min_length=1)
    values: list[AttributeValue] | None = Field(default=None, min_length=1)
    required: StrictBool | None = None

    @model_validator(mode="after")
    def _values_without_question(self) -> AttributePatch:
        if self.question_id is not None and self.values is not None:
            raise ValueError("values are only accepted without question_id")
        return self


class AttributeChange(ZelinqaRequestModel):
    """Create, update or delete an attribute."""

    entity: Literal["attribute"] = "attribute"
    operation: ChangeOperation
    attribute: AttributePatch

    @model_validator(mode="after")
    def _id_unless_create(self) -> AttributeChange:
        _require_id_unless_create(self.operation, self.attribute.id, "attribute")
        return self


#: One configuration operation, discriminated by ``entity``.
ConfigurationChange: TypeAlias = Annotated[
    ObjectiveChange | DimensionChange | SuccessInformationChange | QuestionChange | AttributeChange,
    Field(discriminator="entity"),
]


class ConfigurationChangesRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/configuration/changes``. Applied atomically."""

    expected_draft_revision: int | None = Field(default=None, ge=0)
    changes: list[ConfigurationChange] = Field(min_length=1)


class ConfigurationCreatedChoice(ZelinqaResponseModel):
    """A choice of a created question, with its id."""

    id: str
    label: str


class ConfigurationCreatedElement(ZelinqaResponseModel):
    """An element created by a batch of changes, with its id, given or generated.

    ``change_index`` is the position of the operation in ``changes``.
    ``choices`` lists the choices of a created question, in the order sent.
    """

    entity: ConfigurationCreatedEntity
    id: str
    change_index: int
    choices: list[ConfigurationCreatedChoice] | None = None


class ConfigurationChangesResponse(ZelinqaResponseModel):
    """New draft revision after a batch of changes.

    ``created`` lists the elements the batch created, in the order of the
    operations, with their ids. It is ``None`` when the response has no such
    field, as in the replay of a request recorded before the field existed.
    """

    request_id: str
    draft_revision: int
    applied: int
    warnings: list[ConfigurationIssue]
    created: list[ConfigurationCreatedElement] | None = None


class PublishRequest(ZelinqaRequestModel):
    """Body of ``POST /v1/configuration/publish``."""

    expected_draft_revision: int | None = Field(default=None, ge=0)


class CompilationError(ZelinqaResponseModel):
    """Bounded cause of a compilation failure."""

    code: CompilationErrorCode
    message: str
    details: list[ConfigurationIssue] | None = None


class CompilationStatus(ZelinqaResponseModel):
    """Progress of a publication job."""

    request_id: str
    compilation_id: str
    status: CompilationStatusValue
    draft_revision: int
    created_at: datetime
    updated_at: datetime
    progress: float
    error: CompilationError | None
    configuration_version: str | None


class ErrorEnvelope(ZelinqaResponseModel):
    """Uniform envelope of every business error."""

    code: ErrorCode
    message: str
    request_id: str
    details: dict[str, Any]


# ------------------------------------------------------------------- aliases

#: Friendly alias of :class:`SessionStateResponse`.
SessionState: TypeAlias = SessionStateResponse
#: Friendly alias of :class:`ConfigurationResponse`.
Configuration: TypeAlias = ConfigurationResponse

__all__ = [
    "AttributeChange",
    "AttributePatch",
    "AttributeValue",
    "AttributeValues",
    "AuditActorType",
    "AuditOrigin",
    "Candidate",
    "CandidateChoice",
    "ChangeOperation",
    "ClearDimensionOverride",
    "ClearObjectiveOverride",
    "ClientUpdates",
    "CompilationError",
    "CompilationErrorCode",
    "CompilationStatus",
    "CompilationStatusValue",
    "CompletionRole",
    "Configuration",
    "ConfigurationAuditActor",
    "ConfigurationAuditDiff",
    "ConfigurationAuditEvent",
    "ConfigurationAuditPage",
    "ConfigurationAuditResource",
    "ConfigurationAuditResourceType",
    "ConfigurationChange",
    "ConfigurationChangesRequest",
    "ConfigurationChangesResponse",
    "ConfigurationCreatedChoice",
    "ConfigurationCreatedElement",
    "ConfigurationCreatedEntity",
    "ConfigurationIssue",
    "ConfigurationIssueEntity",
    "ConfigurationResponse",
    "ConfigurationState",
    "ConfiguredAttribute",
    "ConfiguredChoice",
    "ConfiguredChoiceInput",
    "ConfiguredQuestion",
    "ContextUpdate",
    "ConversationMessage",
    "ConversationMessageDelta",
    "ConversationSummary",
    "DataClientUpdate",
    "DataValue",
    "DegradedReason",
    "Dimension",
    "DimensionChange",
    "DimensionClientOverrideView",
    "DimensionEffectiveStatus",
    "DimensionOverrideUpdate",
    "DimensionOverrideValue",
    "DimensionPatch",
    "DimensionProgress",
    "DimensionSelection",
    "DimensionSelectionMode",
    "DomainMetadata",
    "ErrorCode",
    "ErrorEnvelope",
    "ExcludeDimensionOverride",
    "FeedbackRequest",
    "FeedbackResponse",
    "FeedbackResult",
    "InitialHistoryItem",
    "MetadataValue",
    "NextAction",
    "NextRequest",
    "NextResponse",
    "NotApplicableDataUpdate",
    "Objective",
    "ObjectiveChange",
    "ObjectiveClientOverrideView",
    "ObjectiveOverrideUpdate",
    "ObjectiveOverrideValue",
    "ObjectivePatch",
    "ObjectiveProgress",
    "OutcomeSource",
    "PendingDecisionView",
    "PreviousTurn",
    "ProgressStatus",
    "ProgressView",
    "PublicQuestionState",
    "PublicTargetState",
    "PublishRequest",
    "QualificationLevel",
    "QuestionChange",
    "QuestionListResponse",
    "QuestionOutcome",
    "QuestionOutcomeRecord",
    "QuestionPatch",
    "QuestionSelectionMode",
    "QuestionSource",
    "QuestionType",
    "Role",
    "SelectionOptions",
    "SelectionWarning",
    "SessionAttribute",
    "SessionCreateRequest",
    "SessionEventsRequest",
    "SessionState",
    "SessionStateResponse",
    "SessionStatus",
    "SetDataUpdate",
    "SetDimensionOverride",
    "SetObjectiveOverride",
    "StopReason",
    "StructuredAnswer",
    "SuccessInformation",
    "SuccessInformationChange",
    "SuccessInformationPatch",
    "TargetKind",
    "TargetStatus",
    "UnsetDataUpdate",
    "VersionInfo",
    "VisitorAttributeChoice",
    "VisitorAttributes",
    "ZelinqaRequestModel",
    "ZelinqaResponseModel",
]
