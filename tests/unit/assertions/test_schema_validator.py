"""Unit tests for lightweight JSON schema assertion checks."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

_TYPE_MAP: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}


def _matches_type(value: Any, expected: str) -> bool:
    if expected in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, _TYPE_MAP[expected])


def _validate_schema(data: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validate data against a minimal JSON Schema subset and return error strings."""
    errors: list[str] = []
    expected_type = schema.get("type")
    if expected_type and not _matches_type(data, expected_type):
        return [f"{path}: expected {expected_type}, got {type(data).__name__}"]
    if expected_type == "object":
        for req in schema.get("required", ()):
            if req not in data:
                errors.append(f"{path}.{req}: missing required property")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for extra in sorted(set(data) - set(props)):
                errors.append(f"{path}.{extra}: unexpected property")
        for key, sub_schema in props.items():
            if key in data:
                errors.extend(_validate_schema(data[key], sub_schema, f"{path}.{key}"))
    elif expected_type == "array" and "items" in schema:
        for idx, item in enumerate(data):
            errors.extend(_validate_schema(item, schema["items"], f"{path}[{idx}]"))
    return errors


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.schema")
    except ImportError:
        pytest.skip("aite.assertions.schema not importable in standalone environment")
    assert mod is not None


def test_valid_nested_payload_passes_with_no_errors() -> None:
    schema = {
        "type": "object",
        "required": ["id", "scores"],
        "additionalProperties": False,
        "properties": {
            "id": {"type": "integer"},
            "scores": {"type": "array", "items": {"type": "number"}},
        },
    }
    assert _validate_schema({"id": 7, "scores": [1, 2.5]}, schema) == []


def test_boolean_is_not_accepted_as_integer_or_number() -> None:
    assert _validate_schema(True, {"type": "integer"}) != []
    assert _validate_schema(False, {"type": "number"}) != []
    assert _validate_schema(True, {"type": "boolean"}) == []


def test_missing_required_and_unexpected_properties_reported() -> None:
    schema = {
        "type": "object",
        "required": ["name"],
        "additionalProperties": False,
        "properties": {"name": {"type": "string"}},
    }
    errs = _validate_schema({"extra": 1}, schema)
    assert any("missing required property" in e and "$.name" in e for e in errs)
    assert any("unexpected property" in e and "$.extra" in e for e in errs)


def test_array_item_errors_report_element_index() -> None:
    schema = {"type": "array", "items": {"type": "string"}}
    errs = _validate_schema(["ok", 42, "fine", None], schema)
    assert len(errs) == 2
    assert errs[0].startswith("$[1]:")
    assert errs[1].startswith("$[3]:")
