"""Every response model declares exactly the properties of its contract schema.

Response models accept unknown fields, so a property the contract documents
but the model forgets would pass every other test unnoticed. Field names are
compared on the wire, aliases included; types are covered by the examples of
``test_models_contract.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from spec_examples import SPEC_PATH
from zelinqa import models

SCHEMAS: dict[str, Any] = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))["components"][
    "schemas"
]

#: Models of a schema written inline in another one: ``(schema, property)``
#: holding the array whose items they describe.
INLINE_SCHEMAS = {"ConfigurationCreatedChoice": ("ConfigurationCreatedElement", "choices")}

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


def _schema_of(name: str) -> dict[str, Any]:
    if name in INLINE_SCHEMAS:
        parent, prop = INLINE_SCHEMAS[name]
        items = SCHEMAS[parent]["properties"][prop]["items"]
        assert isinstance(items, dict)
        return items
    schema = SCHEMAS[name]
    assert isinstance(schema, dict)
    return schema


def _wire_names(model: type[models.ZelinqaResponseModel]) -> set[str]:
    return {field.alias or name for name, field in model.model_fields.items()}


def test_every_response_model_has_a_contract_schema() -> None:
    unnamed = {model.__name__ for model in RESPONSE_MODELS if model.__name__ not in SCHEMAS}
    assert unnamed == set(INLINE_SCHEMAS)


@pytest.mark.parametrize("model", RESPONSE_MODELS, ids=lambda model: model.__name__)
def test_response_model_fields_match_the_schema_properties(
    model: type[models.ZelinqaResponseModel],
) -> None:
    properties = set(_schema_of(model.__name__).get("properties", {}))
    fields = _wire_names(model)
    assert fields == properties, (
        f"{model.__name__}: missing {sorted(properties - fields)}, "
        f"not in the contract {sorted(fields - properties)}"
    )
