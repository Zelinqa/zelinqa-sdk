"""Execute the visitor-attribute examples of the Python guide with synthetic replies."""

import copy
import re
from pathlib import Path

import zelinqa
from spec_examples import DECISION_NORMALE, PAGE_DE_QUESTIONS, SESSION_NEUVE
from test_configuration_client import CHANGES_APPLIED
from test_configuration_client import sync_client as configuration_client
from test_runtime_client import Recorder, json_response, sync_client

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "usage.md"


def guide_example(marker):
    blocks = re.findall(r"```python\n(.*?)\n```", GUIDE.read_text(encoding="utf-8"), re.DOTALL)
    examples = [block for block in blocks if marker in block]
    assert len(examples) == 1, f"Exactly one guide example contains {marker!r}"
    return compile(examples[0], str(GUIDE), "exec")


def test_session_example_starts_with_attributes_and_updates_them(monkeypatch, capsys):
    updated = copy.deepcopy(SESSION_NEUVE)
    updated["versions"]["state_version"] = 5
    recorder = Recorder(
        json_response(201, SESSION_NEUVE),
        json_response(200, DECISION_NORMALE),
        json_response(200, updated),
    )
    monkeypatch.setattr(zelinqa, "ZelinqaClient", lambda: sync_client(recorder))

    exec(guide_example("session.set_attributes("), {})

    assert [request.url.path for request in recorder.requests] == [
        "/v1/sessions",
        "/v1/sessions/ses_01J8Z/next",
        "/v1/sessions/ses_01J8Z/events",
    ]
    assert recorder.body(0) == {
        "client_reference": "crm-lead-8844",
        "attributes": {"Customer type": "Business"},
    }
    assert recorder.body(2) == {
        "state_version": DECISION_NORMALE["versions"]["state_version"],
        "client_updates": {"attributes": {"customer_type": "Individual"}},
    }
    assert capsys.readouterr().out == "True\n"


def test_configuration_example_creates_attributes_and_filters_questions(monkeypatch, capsys):
    filed = {
        "id": "q_company_number",
        "text": "What is your company registration number?",
        "type": "open",
        "selection_mode": None,
        "source": "user",
        "dimension_id": "so_profil",
        "active": True,
        "choices": [],
        "attribute_values": {"customer_type": ["Business"]},
    }
    page = {**PAGE_DE_QUESTIONS, "state": "draft", "questions": [filed], "total": 1}
    recorder = Recorder(json_response(200, CHANGES_APPLIED), json_response(200, page))
    monkeypatch.setattr(
        zelinqa, "ZelinqaConfigurationClient", lambda: configuration_client(recorder)
    )

    exec(guide_example('"entity": "attribute"'), {})

    assert [request.url.path for request in recorder.requests] == [
        "/v1/configuration/changes",
        "/v1/configuration/questions",
    ]
    assert recorder.body(0) == {
        "changes": [
            {
                "entity": "attribute",
                "operation": "create",
                "attribute": {
                    "id": "customer_type",
                    "name": "Customer type",
                    "question_id": "q_customer_type",
                },
            },
            {
                "entity": "question",
                "operation": "update",
                "question": {
                    "id": "q_company_number",
                    "attribute_values": {"customer_type": ["Business"]},
                },
            },
            {
                "entity": "attribute",
                "operation": "create",
                "attribute": {"name": "Channel", "values": ["Web", "Branch"]},
            },
        ]
    }
    assert dict(recorder.requests[1].url.params) == {
        "state": "draft",
        "attribute_id": "customer_type",
        "attribute_value": "Business",
    }
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == "['q_company_number']"
    assert printed[:-1] == [
        f"{element['change_index']} {element['entity']}" for element in CHANGES_APPLIED["created"]
    ]


def test_errors_example_catches_a_call_refused_before_sending(capsys):
    recorder = Recorder(json_response(201, SESSION_NEUVE), json_response(200, DECISION_NORMALE))
    with sync_client(recorder) as client:
        session = client.start_session()
        session.next()

        exec(guide_example("except ValueError as error:"), {"session": session, "reply": "  "})

    assert len(recorder.requests) == 2
    assert capsys.readouterr().out == (
        "not sent: An open question requires user_text"
        " unless outcome is asked_no_answer or refused\n"
    )
