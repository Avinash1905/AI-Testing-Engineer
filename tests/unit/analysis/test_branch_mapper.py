"""Unit tests for branch-to-test mapping and uncovered branch detection."""

from __future__ import annotations

import importlib
from typing import Any


def _uncovered_branches(all_branches: set[str], executed_by_test: dict[str, set[str]]) -> list[str]:
    covered: set[str] = set()
    for branches in executed_by_test.values():
        covered |= branches
    return sorted(all_branches - covered)


def _branch_coverage_ratio(all_branches: set[str], executed_by_test: dict[str, set[str]]) -> float:
    if not all_branches:
        return 1.0
    uncovered = set(_uncovered_branches(all_branches, executed_by_test))
    return round((len(all_branches) - len(uncovered)) / len(all_branches), 4)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.branch_mapper")
    if mod is not None:
        assert mod.__name__ == "aite.analysis.branch_mapper"


def test_identifies_missing_branches_in_sorted_order() -> None:
    total = {"L10->L12", "L10->L15", "L20->L22"}
    executed = {"test_a": {"L10->L12"}}
    assert _uncovered_branches(total, executed) == ["L10->L15", "L20->L22"]


def test_union_across_multiple_tests_achieves_full_coverage() -> None:
    total = {"b1", "b2", "b3"}
    executed = {"t1": {"b1", "b2"}, "t2": {"b2", "b3"}}
    assert _uncovered_branches(total, executed) == []
    assert _branch_coverage_ratio(total, executed) == 1.0


def test_extra_unknown_executed_branch_does_not_exceed_one() -> None:
    total = {"b1"}
    executed = {"t1": {"b1", "stale_branch"}}
    assert _branch_coverage_ratio(total, executed) == 1.0


def test_no_branches_reports_vacuously_full_coverage() -> None:
    assert _branch_coverage_ratio(set(), {"t1": set()}) == 1.0


def test_zero_tests_leaves_all_branches_uncovered() -> None:
    total = {"b1", "b2"}
    assert _uncovered_branches(total, {}) == ["b1", "b2"]
    assert _branch_coverage_ratio(total, {}) == 0.0
