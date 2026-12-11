"""Visitor attributes: sessions, in-session updates, question filters and errors.

Every path is exercised blocking and async over an ``httpx.MockTransport``, with
the payloads documented in the frozen OpenAPI snapshot.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from spec_examples import (
    DECISION_NORMALE,
    PAGE_DE_QUESTIONS,
    SESSION_NEUVE,
    csv_export_example,
    request_example,
    shared_example,
)
from test_configuration_client import (
    async_client as async_configuration_client,
)
from test_configuration_client import (
    csv_response,
)
from test_configuration_client import (
    sync_client as sync_configuration_client,
)
from test_runtime_client import Recorder, async_client, json_response, sync_client
from zelinqa import (
    ClientUpdates,
    SessionAttribute,
    SessionCreateRequest,
    SessionStateResponse,
    ZelinqaAttributeUnknownError,
    ZelinqaAttributeValueUnknownError,
)

ATTRIBUTE_UNKNOWN = shared_example("AttributInconnu")
ATTRIBUTE_VALUE_UNKNOWN = shared_example("ValeurDAttributInconnue")


def state_after_update(state_version: int) -> dict[str, Any]:
    state = copy.deepcopy(SESSION_NEUVE)
    state["versions"]["state_version"] = state_version
    return state


# ------------------------------------------------------------ create_session


def test_create_session_sends_the_known_attributes() -> None:
    example = request_example("/v1/sessions", "post", "attributs_connus")
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        client.create_session(
            client_reference=example["client_reference"], attributes=example["attributes"]
        )
    assert recorder.last.url.path == "/v1/sessions"
    assert recorder.body() == example


def test_create_session_sends_several_choices_as_a_list() -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        client.create_session(attributes={"channels": ("Web", "Agence"), "customer_type": "Pro"})
    assert recorder.body() == {
        "attributes": {"channels": ["Web", "Agence"], "customer_type": "Pro"}
    }


def test_create_session_omits_attributes_by_default() -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        client.create_session(client_reference="crm-lead-8842")
    assert "attributes" not in recorder.body()


@pytest.mark.parametrize(
    "attributes",
    [
        {"": "Web"},
        {"customer_type": ""},
        {"customer_type": []},
        {"customer_type": 3},
        {},
    ],
    ids=["empty-key", "empty-value", "empty-list", "not-a-label", "empty-object"],
)
def test_create_session_rejects_invalid_attributes_before_sending(attributes: Any) -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        with pytest.raises(ValueError, match="attributes"):
            client.create_session(attributes=attributes)
    assert recorder.requests == []


def test_create_session_leaves_the_number_of_attributes_to_the_api() -> None:
    attributes = {f"attribute_{index}": "Web" for index in range(11)}
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        client.create_session(attributes=attributes)
    assert recorder.body() == {"attributes": attributes}


def test_create_session_raises_the_unknown_attribute_error() -> None:
    recorder = Recorder(json_response(422, ATTRIBUTE_UNKNOWN))
    with sync_client(recorder) as client:
        with pytest.raises(ZelinqaAttributeUnknownError) as raised:
            client.create_session(attributes={"Secteur": "Industrie"})
    assert raised.value.details["known_attributes"] == [
        {"id": "customer_type", "name": "Type de client"}
    ]


def test_start_session_forwards_the_attributes() -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        session = client.start_session(attributes={"customer_type": "Professionnel"})
    assert session.state_version == 0
    assert recorder.body() == {"attributes": {"customer_type": "Professionnel"}}


async def test_async_create_and_start_session_send_the_attributes() -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    async with async_client(recorder) as client:
        await client.create_session(attributes={"Type de client": "Professionnel"})
        session = await client.start_session(
            client_reference="crm-lead-8844", attributes={"customer_type": ["Professionnel"]}
        )
    assert recorder.body(0) == {"attributes": {"Type de client": "Professionnel"}}
    assert recorder.body(1) == {
        "client_reference": "crm-lead-8844",
        "attributes": {"customer_type": ["Professionnel"]},
    }
    assert session.id == "ses_01J8Z"


async def test_async_create_session_raises_the_unknown_value_error() -> None:
    recorder = Recorder(json_response(422, ATTRIBUTE_VALUE_UNKNOWN))
    async with async_client(recorder) as client:
        with pytest.raises(ZelinqaAttributeValueUnknownError) as raised:
            await client.create_session(attributes={"Type de client": "Association"})
    assert raised.value.details["allowed_values"] == ["Particulier", "Professionnel"]


# ---------------------------------------------------- updates in a session


def test_set_attributes_applies_them_without_a_turn() -> None:
    recorder = Recorder(
        json_response(201, SESSION_NEUVE),
        json_response(200, DECISION_NORMALE),
        json_response(200, state_after_update(5)),
    )
    with sync_client(recorder) as client:
        session = client.start_session()
        session.next()
        state = session.set_attributes(
            {"Type de client": "Professionnel"}, idempotency_key="attributes-1"
        )

    assert recorder.last.url.path == "/v1/sessions/ses_01J8Z/events"
    assert recorder.last.headers["Idempotency-Key"] == "attributes-1"
    assert recorder.body() == {
        "state_version": 4,
        "client_updates": {"attributes": {"Type de client": "Professionnel"}},
    }
    # The handle adopts the new state: version and recomputed pending decision.
    assert state.versions.state_version == 5
    assert session.state_version == 5
    assert session.pending_decision is None
    assert session.state is state


def test_set_attributes_leaves_the_handle_untouched_on_an_unknown_value() -> None:
    recorder = Recorder(
        json_response(201, SESSION_NEUVE),
        json_response(200, DECISION_NORMALE),
        json_response(422, ATTRIBUTE_VALUE_UNKNOWN),
    )
    with sync_client(recorder) as client:
        session = client.start_session()
        session.next()
        with pytest.raises(ZelinqaAttributeValueUnknownError):
            session.set_attributes({"Type de client": "Association"})

    assert session.state_version == 4
    assert session.pending_decision is not None
    assert session.pending_decision.decision_id == "dec_7f2a"


def test_set_attributes_rejects_invalid_attributes_before_sending() -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        session = client.start_session()
        with pytest.raises(ValueError, match="attributes"):
            session.set_attributes({"customer_type": []})
    assert len(recorder.requests) == 1


async def test_async_set_attributes() -> None:
    recorder = Recorder(
        json_response(201, SESSION_NEUVE),
        json_response(200, state_after_update(1)),
        json_response(422, ATTRIBUTE_UNKNOWN),
    )
    async with async_client(recorder) as client:
        session = await client.start_session()
        await session.set_attributes({"customer_type": ("Professionnel",)})
        assert session.state_version == 1
        with pytest.raises(ZelinqaAttributeUnknownError):
            await session.set_attributes({"Secteur": "Industrie"})

    assert recorder.body(1) == {
        "state_version": 0,
        "client_updates": {"attributes": {"customer_type": ["Professionnel"]}},
    }
    assert recorder.body(2)["state_version"] == 1
    assert session.state_version == 1


def test_next_sends_attributes_learned_during_the_turn() -> None:
    example = request_example("/v1/sessions/{session_id}/next", "post", "attribut_appris_en_cours")
    recorder = Recorder(json_response(200, DECISION_NORMALE))
    with sync_client(recorder) as client:
        client.next(
            "ses_01J8Z",
            state_version=example["state_version"],
            previous_turn=example["previous_turn"],
            client_updates=ClientUpdates(attributes=example["client_updates"]["attributes"]),
        )
    assert recorder.body() == example


async def test_async_next_raises_the_unknown_attribute_error() -> None:
    recorder = Recorder(json_response(422, ATTRIBUTE_UNKNOWN))
    async with async_client(recorder) as client:
        with pytest.raises(ZelinqaAttributeUnknownError):
            await client.next(
                "ses_01J8Z",
                state_version=7,
                client_updates={"attributes": {"Secteur": "Industrie"}},
            )


def test_apply_events_sends_the_documented_attribute_update() -> None:
    example = request_example(
        "/v1/sessions/{session_id}/events", "post", "attribut_connu_du_client"
    )
    recorder = Recorder(json_response(200, state_after_update(3)))
    with sync_client(recorder) as client:
        client.apply_events(
            "ses_01J8Z",
            state_version=example["state_version"],
            client_updates=example["client_updates"],
        )
    assert recorder.body() == example


def test_request_models_carry_the_attributes() -> None:
    body = SessionCreateRequest(attributes={"customer_type": "Professionnel"})
    assert body.attributes == {"customer_type": "Professionnel"}
    assert ClientUpdates(attributes={"customer_type": ["Professionnel"]}).attributes == {
        "customer_type": ["Professionnel"]
    }


# ---------------------------------------------------------- empty attributes

#: The error names the field and says that one attribute at least is required.
EMPTY_ATTRIBUTES_ERROR = r"attributes\n\s+Dictionary should have at least 1 item"


def test_request_models_refuse_an_empty_attributes_object() -> None:
    with pytest.raises(ValueError, match=EMPTY_ATTRIBUTES_ERROR):
        SessionCreateRequest(attributes={})
    with pytest.raises(ValueError, match=EMPTY_ATTRIBUTES_ERROR):
        ClientUpdates(attributes={})


SYNC_EMPTY_ATTRIBUTE_CALLS: dict[str, Any] = {
    "create_session": lambda client, session: client.create_session(attributes={}),
    "start_session": lambda client, session: client.start_session(attributes={}),
    "client.next": lambda client, session: client.next(
        "ses_01J8Z", state_version=0, client_updates={"attributes": {}}
    ),
    "client.apply_events": lambda client, session: client.apply_events(
        "ses_01J8Z", state_version=0, client_updates={"attributes": {}}
    ),
    "session.set_attributes": lambda client, session: session.set_attributes({}),
    "session.next": lambda client, session: session.next(client_updates={"attributes": {}}),
    "session.apply_events": lambda client, session: session.apply_events(
        client_updates={"attributes": {}}
    ),
}


@pytest.mark.parametrize(
    "call", SYNC_EMPTY_ATTRIBUTE_CALLS.values(), ids=SYNC_EMPTY_ATTRIBUTE_CALLS.keys()
)
def test_sync_calls_refuse_an_empty_attributes_object_before_sending(call: Any) -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    with sync_client(recorder) as client:
        session = client.start_session()
        with pytest.raises(ValueError, match=EMPTY_ATTRIBUTES_ERROR):
            call(client, session)
    assert len(recorder.requests) == 1
    assert session.state_version == 0


ASYNC_EMPTY_ATTRIBUTE_CALLS: dict[str, Any] = {
    "create_session": lambda client, session: client.create_session(attributes={}),
    "start_session": lambda client, session: client.start_session(attributes={}),
    "client.next": lambda client, session: client.next(
        "ses_01J8Z", state_version=0, client_updates={"attributes": {}}
    ),
    "client.apply_events": lambda client, session: client.apply_events(
        "ses_01J8Z", state_version=0, client_updates={"attributes": {}}
    ),
    "session.set_attributes": lambda client, session: session.set_attributes({}),
    "session.next": lambda client, session: session.next(client_updates={"attributes": {}}),
    "session.apply_events": lambda client, session: session.apply_events(
        client_updates={"attributes": {}}
    ),
}


@pytest.mark.parametrize(
    "call", ASYNC_EMPTY_ATTRIBUTE_CALLS.values(), ids=ASYNC_EMPTY_ATTRIBUTE_CALLS.keys()
)
async def test_async_calls_refuse_an_empty_attributes_object_before_sending(call: Any) -> None:
    recorder = Recorder(json_response(201, SESSION_NEUVE))
    async with async_client(recorder) as client:
        session = await client.start_session()
        with pytest.raises(ValueError, match=EMPTY_ATTRIBUTES_ERROR):
            await call(client, session)
    assert len(recorder.requests) == 1
    assert session.state_version == 0


# --------------------------------------------------------- question filters


def test_list_questions_serialises_the_attribute_filters() -> None:
    recorder = Recorder(json_response(200, PAGE_DE_QUESTIONS))
    with sync_configuration_client(recorder) as client:
        client.list_questions(
            state="draft",
            attribute_id="customer_type",
            attribute_value="Professionnel",
            include_unassigned=True,
        )
    assert dict(recorder.last.url.params) == {
        "state": "draft",
        "attribute_id": "customer_type",
        "attribute_value": "Professionnel",
        "include_unassigned": "true",
    }


def test_iter_questions_keeps_the_attribute_filters_on_every_page() -> None:
    first = {**copy.deepcopy(PAGE_DE_QUESTIONS), "next_cursor": "cur_2"}
    last = {**copy.deepcopy(PAGE_DE_QUESTIONS), "next_cursor": None}
    recorder = Recorder(json_response(200, first), json_response(200, last))
    with sync_configuration_client(recorder) as client:
        list(client.iter_questions(attribute_id="customer_type", attribute_value="Particulier"))

    second = dict(recorder.requests[1].url.params)
    assert second == {
        "attribute_id": "customer_type",
        "attribute_value": "Particulier",
        "cursor": "cur_2",
    }


def test_export_questions_csv_keeps_the_attribute_filters() -> None:
    recorder = Recorder(csv_response(csv_export_example()))
    with sync_configuration_client(recorder) as client:
        client.export_questions_csv(attribute_id="customer_type", include_unassigned=False)
    assert dict(recorder.last.url.params) == {
        "attribute_id": "customer_type",
        "include_unassigned": "false",
        "format": "csv",
    }


async def test_async_question_filters() -> None:
    first = {**copy.deepcopy(PAGE_DE_QUESTIONS), "next_cursor": "cur_2"}
    last = {**copy.deepcopy(PAGE_DE_QUESTIONS), "next_cursor": None}
    recorder = Recorder(
        json_response(200, first),
        json_response(200, first),
        json_response(200, last),
        csv_response(csv_export_example()),
    )
    async with async_configuration_client(recorder) as client:
        await client.list_questions(attribute_id="customer_type")
        async for _ in client.iter_questions(attribute_id="customer_type", cursor="cur_1"):
            pass
        await client.export_questions_csv(
            attribute_id="customer_type", attribute_value="Particulier"
        )

    assert dict(recorder.requests[0].url.params) == {"attribute_id": "customer_type"}
    assert dict(recorder.requests[2].url.params) == {
        "attribute_id": "customer_type",
        "cursor": "cur_2",
    }
    assert dict(recorder.requests[3].url.params) == {
        "attribute_id": "customer_type",
        "attribute_value": "Particulier",
        "format": "csv",
    }


# ------------------------------------------------------- known attributes


KNOWN_ATTRIBUTE = {
    "id": "attr_type_client",
    "name": "Type de client",
    "values": ["Professionnel"],
    "source": "client",
}


def state_with_attributes(*attributes: dict[str, Any]) -> dict[str, Any]:
    state = copy.deepcopy(SESSION_NEUVE)
    state["attributes"] = list(attributes)
    return state


def test_get_session_reads_the_known_attributes() -> None:
    recorder = Recorder(json_response(200, state_with_attributes(KNOWN_ATTRIBUTE)))
    with sync_client(recorder) as client:
        state = client.get_session("ses_01J8Z")

    assert state.attributes == [SessionAttribute(**KNOWN_ATTRIBUTE)]
    assert state.attributes[0].values == ["Professionnel"]
    assert state.attributes[0].source == "client"


async def test_async_set_attributes_returns_the_known_attributes() -> None:
    recorder = Recorder(
        json_response(201, SESSION_NEUVE),
        json_response(200, state_with_attributes(KNOWN_ATTRIBUTE)),
    )
    async with async_client(recorder) as client:
        session = await client.start_session()
        state = await session.set_attributes({"Type de client": "Professionnel"})

    assert [attribute.name for attribute in state.attributes] == ["Type de client"]
    assert session.state is state


def test_the_documented_new_session_has_no_known_attribute() -> None:
    assert SessionStateResponse.model_validate(SESSION_NEUVE).attributes == []


def test_a_state_from_an_api_without_the_field_reads_as_no_attribute() -> None:
    older = {key: value for key, value in SESSION_NEUVE.items() if key != "attributes"}
    assert SessionStateResponse.model_validate(older).attributes == []


def test_an_attribute_source_added_later_by_the_api_is_kept() -> None:
    state = SessionStateResponse.model_validate(
        state_with_attributes({**KNOWN_ATTRIBUTE, "values": ["Web", "Phone"], "source": "import"})
    )
    assert state.attributes[0].values == ["Web", "Phone"]
    assert state.attributes[0].source == "import"
