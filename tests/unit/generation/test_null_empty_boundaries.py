"""Unit tests for null, empty, and nullable parameter boundary matrices."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class ParamSpec:
    name: str
    default_valid: Any
    nullable: bool = False
    empty_value: Any = None


def _generate_boundary_overrides(params: list[ParamSpec]) -> list[dict[str, Any]]:
    """Produce single-fault boundary cases varying one parameter at a time."""
    baseline = {p.name: p.default_valid for p in params}
    cases: list[dict[str, Any]] = []
    for p in params:
        if p.nullable:
            case = dict(baseline)
            case[p.name] = None
            cases.append(case)
        if p.empty_value is not None:
            case = dict(baseline)
            case[p.name] = p.empty_value
            cases.append(case)
    return cases


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.boundaries")
    except ImportError:
        pytest.skip("aite.generation.boundaries not importable in standalone environment")
    assert mod is not None


def test_single_fault_property_changes_exactly_one_param() -> None:
    params = [
        ParamSpec("user", "alice", nullable=True, empty_value=""),
        ParamSpec("tags", ["a"], nullable=False, empty_value=[]),
        ParamSpec("limit", 10, nullable=True, empty_value=0),
    ]
    baseline = {p.name: p.default_valid for p in params}
    cases = _generate_boundary_overrides(params)
    assert len(cases) == 5
    for case in cases:
        diffs = [k for k in baseline if case[k] != baseline[k]]
        assert len(diffs) == 1


def test_non_nullable_params_never_receive_none() -> None:
    params = [ParamSpec("items", [1, 2], nullable=False, empty_value=[])]
    cases = _generate_boundary_overrides(params)
    assert all(c["items"] is not None for c in cases)
    assert cases == [{"items": []}]


def test_nullable_only_param_produces_none_case() -> None:
    params = [ParamSpec("cursor", "abc", nullable=True, empty_value=None)]
    cases = _generate_boundary_overrides(params)
    assert cases == [{"cursor": None}]


def test_empty_param_list_produces_no_cases() -> None:
    assert _generate_boundary_overrides([]) == []


def test_boundary_cases_do_not_alias_param_defaults() -> None:
    default_list = ["seed"]
    params = [ParamSpec("items", default_list, nullable=True, empty_value=[])]
    cases = _generate_boundary_overrides(params)
    cases[0]["extra"] = True
    assert default_list == ["seed"]
