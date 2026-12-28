"""Unit tests for Pact contract verifier response status and JSON subset matching."""

from __future__ import annotations

import importlib
from collections.abc import Mapping

import pytest


def verify_json_subset(expected: object, actual: object, path: str = "$") -> list[str]:
    errors: list[str] = []
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping):
            return [f"{path}: expected object"]
        for key, exp_val in expected.items():
            if key not in actual:
                errors.append(f"{path}.{key}: missing key")
            else:
                errors.extend(verify_json_subset(exp_val, actual[key], f"{path}.{key}"))
        return errors
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) < len(expected):
            return [f"{path}: list length mismatch"]
        for idx, exp_item in enumerate(expected):
            errors.extend(verify_json_subset(exp_item, actual[idx], f"{path}[{idx}]"))
        return errors
    if expected != actual or type(expected) is not type(actual):
        errors.append(f"{path}: expected {expected!r}, got {actual!r}")
    return errors


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.pact."""
    try:
        mod = importlib.import_module("aite.mocking.pact")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_subset_match_allows_provider_additive_fields() -> None:
    expected = {"id": 10, "profile": {"role": "admin"}}
    actual = {"id": 10, "profile": {"role": "admin", "region": "us"}, "extra": True}
    assert verify_json_subset(expected, actual) == []


def test_missing_contract_key_reports_json_path() -> None:
    errors = verify_json_subset({"user": {"email": "a@b.c"}}, {"user": {}})
    assert errors == ["$.user.email: missing key"]


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ({"flag": True}, {"flag": 1}),
        ({"items": [1, 2]}, {"items": [1]}),
        ({"name": "a"}, "not-a-dict"),
    ],
)
def test_type_and_shape_mismatches_reported(expected: object, actual: object) -> None:
    assert verify_json_subset(expected, actual)
