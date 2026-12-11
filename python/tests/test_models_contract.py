"""The models must stay generable from the frozen V1 contract.

Mirrors ``nbq-engine/scripts/openapi_check_models.py``: every named schema of
``openapi/nbq-v1.openapi.yaml`` must have a model, and every documented example
— request bodies, responses, shared ``components/responses``, and the
``components/examples`` they reference — must be accepted by the model the
adjacent ``$ref`` names. An example the SDK refuses means the contract and the
SDK have drifted apart.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

import pytest
import yaml
import zelinqa
from pydantic import BaseModel, TypeAdapter, ValidationError
from zelinqa import models

SCHEMA_PREFIX = "#/components/schemas/"
EXAMPLE_PREFIX = "#/components/examples/"

#: Routes removed from the API. Neither the snapshot nor the SDK may expose them.
RETIRED_PATHS = ("/v1/next-questions", "/v1/sessions/{session_id}/conversion")
RETIRED_SCHEMA_PREFIX = "Legacy"

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = REPO_ROOT / "openapi" / "nbq-v1.openapi.yaml"

#: ``(location, schema name, example value)``.
Example = tuple[str, str, Any]


def _load_spec() -> dict[str, Any]:
    document = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict), f"{SPEC_PATH} is not a YAML mapping"
    return document


SPEC: dict[str, Any] = _load_spec()


def _resolve_example(document: dict[str, Any], node: dict[str, Any]) -> Any:
    ref = node.get("$ref")
    if ref is None:
        return node.get("value")
    assert ref.startswith(EXAMPLE_PREFIX), f"unsupported example reference: {ref}"
    name = ref.removeprefix(EXAMPLE_PREFIX)
    shared = document["components"]["examples"]
    assert name in shared, f"dangling example reference: {ref}"
    return shared[name].get("value")


def _iter_examples(document: dict[str, Any], node: Any, location: str) -> Iterator[Example]:
    """Walk the whole document, yielding every ``content`` with a named schema."""

    if isinstance(node, list):
        for index, child in enumerate(node):
            yield from _iter_examples(document, child, f"{location}/{index}")
        return
    if not isinstance(node, dict):
        return

    content = node.get("content")
    if isinstance(content, dict):
        for media, body in content.items():
            if not isinstance(body, dict):
                continue
            schema = body.get("schema")
            ref = schema.get("$ref") if isinstance(schema, dict) else None
            if not isinstance(ref, str) or not ref.startswith(SCHEMA_PREFIX):
                continue
            name = ref.removeprefix(SCHEMA_PREFIX)
            where = f"{location}/content/{media}"
            if isinstance(body.get("examples"), dict):
                for label, example in body["examples"].items():
                    yield (
                        f"{where}/examples/{label}",
                        name,
                        _resolve_example(document, example),
                    )
            elif "example" in body:
                yield f"{where}/example", name, body["example"]

    for key, child in node.items():
        yield from _iter_examples(document, child, f"{location}/{key}")


EXAMPLES: list[Example] = list(_iter_examples(SPEC, SPEC, ""))
SCHEMA_NAMES: list[str] = sorted(SPEC["components"]["schemas"])


def _validate(name: str, value: Any) -> None:
    target = getattr(models, name, None)
    assert target is not None, f"nbq.models has no {name}"
    if isinstance(target, type) and issubclass(target, BaseModel):
        target.model_validate(value)
    else:
        # Discriminated unions and enumerations are type aliases, not classes.
        TypeAdapter(target).validate_python(value)


def test_spec_snapshot_is_readable() -> None:
    assert SPEC["info"]["version"] == "1.0.0"
    assert SPEC["openapi"].startswith("3.1")


@pytest.mark.parametrize(
    "relative_path",
    [
        "README.md",
        "python/README.md",
        "typescript/README.md",
        "RELEASING.md",
        "openapi/nbq-v1.openapi.yaml",
        "typescript/src/types.ts",
        "typescript/src/generated/openapi.d.ts",
    ],
)
def test_public_documentation_describes_current_api(relative_path: str) -> None:
    text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
    assert not re.search(r"\bv?0\.9\b", text, re.IGNORECASE), relative_path


def test_every_named_schema_has_a_model() -> None:
    missing = [name for name in SCHEMA_NAMES if not hasattr(models, name)]
    assert not missing, f"no model for: {', '.join(missing)}"


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_named_schema_is_exposed(name: str) -> None:
    target = getattr(models, name, None)
    assert target is not None, f"nbq.models has no {name}"
    schema = SPEC["components"]["schemas"][name]
    if schema.get("type") == "string" and "enum" in schema:
        # A closed enumeration is a Literal alias, never a class.
        assert not isinstance(target, type), f"{name} should be a Literal alias"


ENUM_SCHEMA_NAMES = [
    name
    for name in SCHEMA_NAMES
    if SPEC["components"]["schemas"][name].get("type") == "string"
    and "enum" in SPEC["components"]["schemas"][name]
]

#: Enumerations a client sends, or that drive the response shape: a value outside
#: the contract must be rejected. Every other enumeration is emitted by the server
#: only and stays open to values added by a later API release.
CLOSED_ENUMS = {
    "ChangeOperation",
    "CompletionRole",
    "DimensionSelectionMode",
    "FeedbackResult",
    "NextAction",
    "ObjectiveOverrideValue",
    "QualificationLevel",
    "QuestionOutcome",
    "QuestionSelectionMode",
    "QuestionSource",
    "QuestionType",
    "Role",
}


def _documented_values(target: Any) -> set[str]:
    """Values of a ``Literal`` alias, or of the ``Literal`` part of an open alias."""

    args = get_args(target)
    if str in args:
        (literal,) = (arg for arg in args if arg is not str)
        return set(get_args(literal))
    return set(args)


@pytest.mark.parametrize("name", ENUM_SCHEMA_NAMES)
def test_enumeration_lists_the_documented_values(name: str) -> None:
    target = getattr(models, name)
    assert _documented_values(target) == set(SPEC["components"]["schemas"][name]["enum"])


def _is_enumeration(target: Any) -> bool:
    if get_origin(target) is Literal:
        return True
    return get_origin(target) is Union and any(
        get_origin(arg) is Literal for arg in get_args(target)
    )


#: Every enumeration alias the SDK exports, named in the contract or inline.
ENUM_ALIASES = sorted(name for name in models.__all__ if _is_enumeration(getattr(models, name)))


def test_closed_enumerations_exist() -> None:
    assert set(ENUM_ALIASES) >= CLOSED_ENUMS
    assert "StopReason" in ENUM_ALIASES and "StopReason" not in CLOSED_ENUMS


@pytest.mark.parametrize("name", ENUM_ALIASES)
def test_only_server_enumerations_accept_unknown_values(name: str) -> None:
    adapter = TypeAdapter(getattr(models, name))
    if name in CLOSED_ENUMS:
        with pytest.raises(ValidationError):
            adapter.validate_python("a_value_from_a_later_release")
    else:
        assert adapter.validate_python("a_value_from_a_later_release") == (
            "a_value_from_a_later_release"
        )


def test_retired_routes_are_absent() -> None:
    paths = [path for path in RETIRED_PATHS if path in SPEC["paths"]]
    assert not paths, f"the snapshot still documents: {', '.join(paths)}"
    schemas = [name for name in SCHEMA_NAMES if name.startswith(RETIRED_SCHEMA_PREFIX)]
    assert not schemas, f"the snapshot still documents: {', '.join(schemas)}"
    leaked = [name for name in dir(models) if name.startswith(RETIRED_SCHEMA_PREFIX)]
    assert not leaked, f"the SDK must not expose: {', '.join(leaked)}"


def test_the_contract_documents_examples() -> None:
    assert len(EXAMPLES) >= 30, f"only {len(EXAMPLES)} examples found, the walker is wrong"


@pytest.mark.parametrize(
    ("location", "name", "value"),
    EXAMPLES,
    ids=[location for location, _, _ in EXAMPLES],
)
def test_example_validates_against_its_schema(location: str, name: str, value: Any) -> None:
    assert value is not None, f"{location}: example has no value"
    _validate(name, value)


@pytest.mark.parametrize("label", sorted(SPEC["components"]["examples"]))
def test_shared_example_is_reached_by_the_walker(label: str) -> None:
    referenced = {
        name
        for name, node in SPEC["components"]["examples"].items()
        if any(value is node.get("value") for _, _, value in EXAMPLES)
    }
    assert label in referenced, f"components/examples/{label} is never validated"


def test_error_envelope_examples_cover_every_error_code() -> None:
    seen = {
        value["code"]
        for _, name, value in EXAMPLES
        if name == "ErrorEnvelope" and isinstance(value, dict)
    }
    documented = set(SPEC["components"]["schemas"]["ErrorCode"]["enum"])
    assert seen == documented, f"error codes without an example: {sorted(documented - seen)}"


#: Base classes of the models: reachable through ``zelinqa.models`` only.
MODEL_BASE_CLASSES = frozenset({"ZelinqaRequestModel", "ZelinqaResponseModel"})


def test_every_public_model_is_exported_from_the_package() -> None:
    public = set(models.__all__) - MODEL_BASE_CLASSES
    missing = sorted(public - set(zelinqa.__all__))
    assert missing == [], f"models missing from zelinqa.__all__: {missing}"
    for name in public:
        assert getattr(zelinqa, name) is getattr(models, name), name
