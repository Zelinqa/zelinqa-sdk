"""Request models check the structure of a body and leave its limits to the API.

A length, a count or a numeric range is a limit the API may raise. Checking it
in the SDK would refuse a body the API accepts until a new SDK release. The
structure stays checked before any request: types, required fields,
enumerations, fields that exclude each other, and the values that cannot be
empty.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from zelinqa import (
    AttributePatch,
    ClientUpdates,
    ConfigurationChangesRequest,
    ConversationMessageDelta,
    ConversationSummary,
    DimensionPatch,
    DimensionSelection,
    FeedbackRequest,
    InitialHistoryItem,
    NextRequest,
    ObjectivePatch,
    PreviousTurn,
    QuestionChange,
    QuestionPatch,
    SelectionOptions,
    SessionCreateRequest,
    StructuredAnswer,
    SuccessInformationPatch,
    models,
)
from zelinqa.models import ZelinqaRequestModel

REQUEST_MODELS = sorted(
    (
        target
        for name in models.__all__
        if isinstance(target := getattr(models, name), type)
        and issubclass(target, ZelinqaRequestModel)
        and target is not ZelinqaRequestModel
    ),
    key=lambda model: model.__name__,
)

#: JSON Schema keywords that express a limit the API may relax.
LIMIT_KEYWORDS = frozenset(
    {"maxLength", "maxItems", "maxProperties", "maximum", "exclusiveMaximum", "exclusiveMinimum"}
)
#: Minimums kept: one item or character for the values that cannot be empty.
NON_EMPTY_KEYWORDS = frozenset({"minLength", "minItems", "minProperties"})


def _limits(node: Any, path: str) -> Iterator[str]:
    if isinstance(node, list):
        for index, child in enumerate(node):
            yield from _limits(child, f"{path}/{index}")
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        where = f"{path}/{key}"
        if key in LIMIT_KEYWORDS:
            yield f"{where}={value}"
        elif key in NON_EMPTY_KEYWORDS and value != 1:
            yield f"{where}={value}"
        elif key == "minimum" and value != 0:
            # A version, a revision or a position is never negative.
            yield f"{where}={value}"
        yield from _limits(value, where)


def test_the_request_models_are_found() -> None:
    assert len(REQUEST_MODELS) >= 30
    assert SessionCreateRequest in REQUEST_MODELS


@pytest.mark.parametrize("model", REQUEST_MODELS, ids=lambda model: model.__name__)
def test_request_model_carries_no_limit(model: type[BaseModel]) -> None:
    schema = model.model_json_schema(mode="validation")
    assert list(_limits(schema, model.__name__)) == []


def _ids(count: int) -> list[str]:
    return [f"id_{index}" for index in range(count)]


#: Each body goes beyond a limit the SDK used to check before sending.
BEYOND_FORMER_LIMITS: dict[str, Callable[[], BaseModel]] = {
    "max_turns": lambda: SessionCreateRequest(max_turns=101),
    "max_turns zero": lambda: SessionCreateRequest(max_turns=0),
    "eleven attributes": lambda: SessionCreateRequest(
        attributes={f"attribute_{index}": "Web" for index in range(11)}
    ),
    "long attribute choice": lambda: ClientUpdates(attributes={"customer_type": "x" * 501}),
    "fifty-one attribute choices": lambda: ClientUpdates(attributes={"channels": _ids(51)}),
    "long client_reference": lambda: SessionCreateRequest(client_reference="x" * 129),
    "long initial_history": lambda: SessionCreateRequest(
        initial_history=[InitialHistoryItem(role="user", text="Hello")] * 101
    ),
    "long user_text": lambda: PreviousTurn(user_text="x" * 8001),
    "fifty-one choice_ids": lambda: StructuredAnswer(choice_ids=_ids(51)),
    "long free_text": lambda: StructuredAnswer(choice_ids=["a"], free_text="x" * 4001),
    "long summary": lambda: ConversationSummary(text="x" * 16001),
    "long message delta": lambda: ConversationMessageDelta(
        messages=[{"role": "user", "text": "Hello"}] * 101
    ),
    "long data updates": lambda: ClientUpdates(
        data=[{"id": f"si_{index}", "operation": "unset"} for index in range(101)]
    ),
    "candidate_count": lambda: SelectionOptions(candidate_count=11),
    "excluded_question_ids": lambda: SelectionOptions(excluded_question_ids=_ids(501)),
    "dimension ids": lambda: DimensionSelection(ids=_ids(101), mode="prefer"),
    "fifty-one metadata": lambda: FeedbackRequest(
        result="success", metadata={f"key_{index}": index for index in range(51)}
    ),
    "objective tunables": lambda: ObjectivePatch(
        max_turns=500, candidates_per_call=11, order_strength=1.5, description="x" * 4001
    ),
    "long dimension name": lambda: DimensionPatch(name="x" * 201),
    "long success information label": lambda: SuccessInformationPatch(label="x" * 201),
    "long question": lambda: QuestionPatch(
        text="x" * 4001, choices=[{"label": f"Choice {index}"} for index in range(51)]
    ),
    "long choice label": lambda: QuestionPatch(choices=[{"label": "x" * 501}]),
    "eleven sorted attributes": lambda: QuestionPatch(
        attribute_values={f"attribute_{index}": ["Web"] for index in range(11)}
    ),
    "twenty-one sorted values": lambda: DimensionPatch(
        attribute_values={"channel": [f"Value {index}" for index in range(21)]}
    ),
    "long attribute id": lambda: AttributePatch(id="a" * 129),
    "long attribute name and value": lambda: AttributePatch(name="x" * 61, values=["v" * 61]),
    "one typed value": lambda: AttributePatch(values=["Only one"]),
    "five hundred and one changes": lambda: ConfigurationChangesRequest(
        changes=[QuestionChange(operation="delete", question={"id": "q_old"})] * 501
    ),
}


@pytest.mark.parametrize(
    "build", BEYOND_FORMER_LIMITS.values(), ids=list(BEYOND_FORMER_LIMITS.keys())
)
def test_a_body_beyond_a_former_limit_is_left_to_the_api(build: Callable[[], BaseModel]) -> None:
    body = build()
    assert body.model_dump(mode="json", by_alias=True, exclude_none=True)


#: Each body is malformed whatever the API's limits are.
MALFORMED: dict[str, Callable[[], BaseModel]] = {
    "empty attributes": lambda: SessionCreateRequest(attributes={}),
    "empty attribute key": lambda: SessionCreateRequest(attributes={"": "Web"}),
    "empty attribute choice": lambda: SessionCreateRequest(attributes={"customer_type": ""}),
    "empty attribute list": lambda: SessionCreateRequest(attributes={"customer_type": []}),
    "attribute choice not a label": lambda: SessionCreateRequest(attributes={"customer_type": 3}),
    "empty client_reference": lambda: SessionCreateRequest(client_reference=""),
    "max_turns not a number": lambda: SessionCreateRequest(max_turns="many"),  # type: ignore[arg-type]
    "negative state_version": lambda: NextRequest(state_version=-1),
    "negative order_position": lambda: DimensionPatch(order_position=-1),
    "negative draft revision": lambda: ConfigurationChangesRequest(
        expected_draft_revision=-1,
        changes=[QuestionChange(operation="delete", question={"id": "q_old"})],
    ),
    "empty previous_turn": lambda: PreviousTurn(),
    "unknown outcome": lambda: PreviousTurn(outcome="maybe"),  # type: ignore[arg-type]
    "no choice_ids": lambda: StructuredAnswer(choice_ids=[]),
    "duplicate choice_ids": lambda: StructuredAnswer(choice_ids=["a", "a"]),
    "empty summary": lambda: ConversationSummary(text=""),
    "empty message delta": lambda: ConversationMessageDelta(messages=[]),
    "empty client_updates": lambda: ClientUpdates(),
    "no dimension ids": lambda: DimensionSelection(ids=[], mode="prefer"),
    "unknown selection mode": lambda: DimensionSelection(ids=["a"], mode="force"),  # type: ignore[arg-type]
    "empty objective": lambda: ObjectivePatch(),
    "no changes": lambda: ConfigurationChangesRequest(changes=[]),
    "attribute id with a space": lambda: AttributePatch(id="bad id"),
    "attribute value with a pipe": lambda: AttributePatch(values=["Web|Branch"]),
    "no typed value": lambda: AttributePatch(values=[]),
    "values and question_id": lambda: AttributePatch(question_id="q_channel", values=["Web"]),
    "update without id": lambda: QuestionChange(operation="update", question={"text": "Budget?"}),
    "unknown field": lambda: PreviousTurn.model_validate({"user_text": "hello", "typo": 1}),
}


@pytest.mark.parametrize("build", MALFORMED.values(), ids=list(MALFORMED.keys()))
def test_a_malformed_body_is_still_refused_before_sending(build: Callable[[], BaseModel]) -> None:
    with pytest.raises(ValidationError):
        build()
