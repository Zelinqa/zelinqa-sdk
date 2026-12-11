"""Fields added to a response by a later API release are kept, never sent back.

Response models accept unknown fields and expose them in ``model_extra``;
``model_dump()`` includes them. Request models still refuse unknown fields, and
a choice read from the configuration sends only its documented fields when it
is used in a change, because the change schemas refuse unknown properties.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError
from spec_examples import CONFIGURATION_PUBLIEE, DECISION_NORMALE
from test_configuration_client import CHANGES_APPLIED
from test_configuration_client import Recorder as ConfigurationRecorder
from test_configuration_client import json_response as configuration_json
from test_configuration_client import sync_client as configuration_client
from test_runtime_client import Recorder, async_client, json_response, sync_client
from zelinqa import NextRequest, QuestionChange, QuestionPatch, models

LATER_FIELD = "a_field_from_a_later_release"


def _decision_with_later_fields() -> dict[str, Any]:
    payload = copy.deepcopy(DECISION_NORMALE)
    payload[LATER_FIELD] = {"anything": True}
    payload["candidates"][0][LATER_FIELD] = "on a candidate"
    payload["progress"]["objective"][LATER_FIELD] = 3
    return payload


def _assert_later_fields_kept(decision: models.NextResponse) -> None:
    assert decision.model_extra == {LATER_FIELD: {"anything": True}}
    assert decision.candidates[0].model_extra == {LATER_FIELD: "on a candidate"}
    assert decision.progress.objective.model_extra == {LATER_FIELD: 3}
    dumped = decision.model_dump()
    assert dumped[LATER_FIELD] == {"anything": True}
    assert dumped["candidates"][0][LATER_FIELD] == "on a candidate"
    assert dumped["progress"]["objective"][LATER_FIELD] == 3


def test_sync_responses_keep_fields_added_by_a_later_release() -> None:
    recorder = Recorder(json_response(200, _decision_with_later_fields()))
    with sync_client(recorder) as client:
        decision = client.next("ses_01J8Z", state_version=24)
    _assert_later_fields_kept(decision)


async def test_async_responses_keep_fields_added_by_a_later_release() -> None:
    recorder = Recorder(json_response(200, _decision_with_later_fields()))
    async with async_client(recorder) as client:
        decision = await client.next("ses_01J8Z", state_version=24)
    _assert_later_fields_kept(decision)


RESPONSE_MODELS = sorted(
    {
        model
        for model in vars(models).values()
        if isinstance(model, type)
        and issubclass(model, models.ZelinqaResponseModel)
        and model is not models.ZelinqaResponseModel
    },
    key=lambda model: model.__name__,
)


@pytest.mark.parametrize("model", RESPONSE_MODELS, ids=lambda model: model.__name__)
def test_every_response_model_keeps_unknown_fields(
    model: type[models.ZelinqaResponseModel],
) -> None:
    assert model.model_config.get("extra") == "allow"


def test_request_models_still_refuse_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        NextRequest.model_validate({"state_version": 1, LATER_FIELD: True})


def test_a_choice_read_back_sends_only_its_documented_fields() -> None:
    configuration = copy.deepcopy(CONFIGURATION_PUBLIEE)
    question = next(question for question in configuration["questions"] if question["choices"])
    question["choices"][0][LATER_FIELD] = 2
    recorder = ConfigurationRecorder(
        configuration_json(200, configuration), configuration_json(200, CHANGES_APPLIED)
    )
    with configuration_client(recorder) as client:
        read = next(item for item in client.get_configuration().questions if item.choices)
        assert read.choices[0].model_extra == {LATER_FIELD: 2}
        patch = QuestionPatch(id=read.id, choices=read.choices)
        client.apply_changes([QuestionChange(operation="update", question=patch)])

    sent = recorder.body()["changes"][0]["question"]["choices"]
    documented = [
        choice.model_dump(exclude={LATER_FIELD}, exclude_none=True) for choice in read.choices
    ]
    assert sent == documented
    assert all(LATER_FIELD not in choice for choice in sent)
