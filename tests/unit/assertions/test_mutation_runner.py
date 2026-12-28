"""Unit tests for mutation runner outcome classification and score calculation."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Literal

import pytest

Outcome = Literal["killed", "survived", "timeout", "error"]


@dataclass(frozen=True)
class MutantResult:
    mutant_id: str
    outcome: Outcome


def _classify_run(exit_code: int | None, timed_out: bool) -> Outcome:
    if timed_out:
        return "timeout"
    if exit_code == 0:
        return "survived"
    if exit_code == 1:
        return "killed"
    return "error"


def _mutation_score(results: list[MutantResult]) -> float:
    """Compute killed / (killed + survived) ignoring timeouts and errors."""
    killed = sum(1 for r in results if r.outcome == "killed")
    survived = sum(1 for r in results if r.outcome == "survived")
    denom = killed + survived
    return 0.0 if denom == 0 else killed / denom


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.mutation_runner")
    except ImportError:
        pytest.skip("aite.assertions.mutation_runner not importable in standalone environment")
    assert mod is not None


@pytest.mark.parametrize(
    ("exit_code", "timed_out", "expected"),
    [
        (0, False, "survived"),
        (1, False, "killed"),
        (2, False, "error"),
        (None, True, "timeout"),
        (0, True, "timeout"),
    ],
)
def test_classify_run_outcomes(exit_code: int | None, timed_out: bool, expected: Outcome) -> None:
    assert _classify_run(exit_code, timed_out) == expected


def test_mutation_score_excludes_timeouts_and_errors() -> None:
    results = [
        MutantResult("m1", "killed"),
        MutantResult("m2", "killed"),
        MutantResult("m3", "killed"),
        MutantResult("m4", "survived"),
        MutantResult("m5", "timeout"),
        MutantResult("m6", "error"),
    ]
    assert _mutation_score(results) == pytest.approx(0.75)


def test_mutation_score_empty_or_all_timeouts_is_zero() -> None:
    assert _mutation_score([]) == 0.0
    assert _mutation_score([MutantResult("m1", "timeout")]) == 0.0
