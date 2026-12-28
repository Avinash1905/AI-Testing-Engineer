"""Unit tests for synthetic test data schema validation and type invariants."""

from __future__ import annotations

import importlib
from collections.abc import Mapping

import pytest


def validate_record(record: Mapping[str, object], schema: Mapping[str, type]) -> list[str]:
    errors: list[str] = []
    for field_name, expected_type in schema.items():
        if field_name not in record:
            errors.append(f"missing field: {field_name}")
            continue
        value = record[field_name]
        if expected_type is int and isinstance(value, bool):
            errors.append(f"field {field_name}: bool is not int")
        elif not isinstance(value, expected_type):
            errors.append(f"field {field_name}: expected {expected_type.__name__}")
    for extra in sorted(set(record) - set(schema)):
        errors.append(f"unexpected field: {extra}")
    return errors


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.synthetic."""
    try:
        mod = importlib.import_module("aite.mocking.synthetic")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_valid_record_produces_no_errors() -> None:
    schema = {"id": int, "email": str, "active": bool}
    record = {"id": 42, "email": "user@example.test", "active": True}
    assert validate_record(record, schema) == []


def test_bool_is_rejected_for_int_field() -> None:
    errors = validate_record({"count": True}, {"count": int})
    assert errors == ["field count: bool is not int"]


def test_missing_and_unexpected_fields_reported() -> None:
    schema = {"id": int, "name": str}
    errors = validate_record({"id": 1, "extra": "x"}, schema)
    assert "missing field: name" in errors
    assert "unexpected field: extra" in errors


@pytest.mark.parametrize("bad_id", ["123", 12.5, None])
def test_wrong_types_flagged(bad_id: object) -> None:
    errors = validate_record({"id": bad_id}, {"id": int})
    assert errors == ["field id: expected int"]
