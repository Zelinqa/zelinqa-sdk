"""Execute the property example of the Python guide with synthetic HTTP replies."""

import re
from pathlib import Path

import zelinqa
from spec_examples import PAGE_DE_QUESTIONS
from test_configuration_client import CHANGES_APPLIED, Recorder, json_response, sync_client

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "usage.md"


def property_example():
    blocks = re.findall(r"```python\n(.*?)\n```", GUIDE.read_text(encoding="utf-8"), re.DOTALL)
    examples = [block for block in blocks if '"entity": "property"' in block]
    assert len(examples) == 1, "Exactly one guide example creates a property"
    return compile(examples[0], str(GUIDE), "exec")


def test_property_example_creates_a_property_and_files_a_question(monkeypatch, capsys):
    filed = {
        "id": "q_company_number",
        "text": "What is your company registration number?",
        "type": "open",
        "selection_mode": None,
        "source": "user",
        "dimension_id": "so_profil",
        "active": True,
        "choices": [],
        "properties": {"customer_type": ["Business"]},
    }
    page = {**PAGE_DE_QUESTIONS, "state": "draft", "questions": [filed], "total": 1}
    recorder = Recorder(json_response(200, CHANGES_APPLIED), json_response(200, page))
    monkeypatch.setattr(zelinqa, "ZelinqaConfigurationClient", lambda: sync_client(recorder))

    exec(property_example(), {})

    assert [request.url.path for request in recorder.requests] == [
        "/v1/configuration/changes",
        "/v1/configuration/questions",
    ]
    assert recorder.body(0) == {
        "changes": [
            {
                "entity": "property",
                "operation": "create",
                "property": {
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
                    "properties": {"customer_type": ["Business"]},
                },
            },
        ],
    }
    assert dict(recorder.requests[1].url.params) == {
        "state": "draft",
        "property_id": "customer_type",
        "property_value": "Business",
    }
    assert capsys.readouterr().out == "['q_company_number']\n"
