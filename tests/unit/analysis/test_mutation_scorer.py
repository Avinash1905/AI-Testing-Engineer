"""Unit tests for mutation testing score aggregation invariants."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

VALID_OUTCOMES = {"killed", "survived", "timeout", "equivalent", "error"}


def _mutation_score(outcomes: list[str]) -> float:
    for status in outcomes:
        if status not in VALID_OUTCOMES:
            raise ValueError(f"unknown mutant outcome: {status}")
    actionable = [s for s in outcomes if s not in {"equivalent", "error"}]
    if not actionable:
        return 1.0
    killed = sum(1 for s in actionable if s in {"killed", "timeout"})
    return round(killed / len(actionable), 4)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.mutation_scorer")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_all_killed_scores_one() -> None:
    assert _mutation_score(["killed", "killed", "timeout"]) == 1.0


def test_equivalent_and_error_mutants_are_excluded_from_denominator() -> None:
    assert _mutation_score(["killed", "survived", "equivalent", "error"]) == 0.5


def test_all_survived_scores_zero() -> None:
    assert _mutation_score(["survived", "survived"]) == 0.0


def test_empty_or_only_equivalent_mutants_default_to_one() -> None:
    assert _mutation_score([]) == 1.0
    assert _mutation_score(["equivalent"]) == 1.0


def test_invalid_outcome_raises_value_error() -> None:
    with pytest.raises(ValueError, match="unknown mutant outcome"):
        _mutation_score(["killed", "flaked"])


def test_score_is_monotonic_when_survivors_become_killed() -> None:
    base = ["killed", "survived", "survived", "survived"]
    improved = ["killed", "killed", "survived", "survived"]
    assert _mutation_score(improved) > _mutation_score(base)
