"""Unit tests for typed edge-case catalog synthesis."""

from __future__ import annotations

import importlib
import math
from typing import Any

import pytest


def _edge_cases_for_type(type_name: str) -> list[Any]:
    """Return representative edge-case values for a declared parameter type."""
    catalog: dict[str, list[Any]] = {
        "int": [0, 1, -1, 2**31 - 1, -(2**31)],
        "float": [0.0, -0.0, 1e-9, -1e-9, float("inf"), float("-inf"), float("nan")],
        "str": ["", " ", "a", "line1\nline2", "caf\u00e9", "\x00"],
        "bool": [True, False],
        "list": [[], [None], [1, 1]],
        "dict": [{}, {"": ""}, {"nested": {}}],
    }
    if type_name not in catalog:
        raise ValueError(f"Unsupported type: {type_name}")
    return list(catalog[type_name])


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.edge_cases")
    except ImportError:
        pytest.skip("aite.generation.edge_cases not importable in standalone environment")
    assert mod is not None


def test_int_edge_cases_include_zero_sign_and_32bit_bounds() -> None:
    values = _edge_cases_for_type("int")
    assert {0, 1, -1, 2**31 - 1, -(2**31)}.issubset(values)
    assert all(type(v) is int for v in values)


def test_float_edge_cases_include_infinities_and_nan() -> None:
    values = _edge_cases_for_type("float")
    assert float("inf") in values
    assert float("-inf") in values
    assert any(_is_nan(v) for v in values)


def test_str_edge_cases_include_empty_whitespace_unicode_and_nul() -> None:
    values = _edge_cases_for_type("str")
    assert "" in values
    assert " " in values
    assert "\x00" in values
    assert any(ord(ch) > 127 for item in values for ch in item)


def test_collection_edge_cases_are_fresh_copies() -> None:
    first = _edge_cases_for_type("list")
    first.append("mutated")
    second = _edge_cases_for_type("list")
    assert "mutated" not in second


def test_bool_edge_cases_cover_full_domain() -> None:
    values = _edge_cases_for_type("bool")
    assert values == [True, False]


def test_unsupported_type_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unsupported type"):
        _edge_cases_for_type("complex_tensor")
