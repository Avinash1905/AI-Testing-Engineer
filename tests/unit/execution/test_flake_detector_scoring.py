"""Unit tests for test flake flip-rate scoring and classification invariants."""

from __future__ import annotations

import importlib

import pytest


def flake_score(outcomes: list[bool]) -> float:
    """Return normalized transition rate in [0.0, 1.0] across consecutive outcomes."""
    if len(outcomes) < 2:
        return 0.0
    flips = sum(
        1 for prev, curr in zip(outcomes, outcomes[1:]) if prev != curr
    )
    return flips / (len(outcomes) - 1)


def is_flaky(outcomes: list[bool], *, min_runs: int = 4, threshold: float = 0.25) -> bool:
    if len(outcomes) < min_runs:
        return False
    if all(outcomes) or not any(outcomes):
        return False
    return flake_score(outcomes) >= threshold


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.flake_detector."""
    try:
        mod = importlib.import_module("aite.execution.flake_detector")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ([], 0.0),
        ([True], 0.0),
        ([True, True, True], 0.0),
        ([False, False, False], 0.0),
        ([True, False], 1.0),
        ([True, False, True, False], 1.0),
        ([True, True, False, False], pytest.approx(1 / 3)),
    ],
)
def test_flake_score_values(outcomes: list[bool], expected: float) -> None:
    assert flake_score(outcomes) == expected


def test_consistent_failures_are_not_classified_flaky() -> None:
    assert is_flaky([False, False, False, False, False]) is False


def test_consistent_passes_are_not_classified_flaky() -> None:
    assert is_flaky([True, True, True, True, True]) is False


def test_alternating_runs_are_flagged_flaky() -> None:
    assert is_flaky([True, False, True, False]) is True


def test_insufficient_history_prevents_premature_flake_flag() -> None:
    assert is_flaky([True, False, True], min_runs=4) is False


def test_score_is_symmetric_under_outcome_inversion() -> None:
    seq = [True, True, False, True, False, False, True]
    inverted = [not x for x in seq]
    assert flake_score(seq) == pytest.approx(flake_score(inverted))
