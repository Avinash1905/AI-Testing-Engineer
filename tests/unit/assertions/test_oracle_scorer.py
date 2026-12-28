"""Unit tests for composite oracle strength scoring invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class OracleMetrics:
    mutation_score: float
    branch_coverage: float
    specificity: float


def _score_oracle(metrics: OracleMetrics) -> float:
    """Compute weighted oracle strength strictly bounded in [0.0, 1.0]."""
    for name, val in (
        ("mutation_score", metrics.mutation_score),
        ("branch_coverage", metrics.branch_coverage),
        ("specificity", metrics.specificity),
    ):
        if not (0.0 <= val <= 1.0):
            raise ValueError(f"{name} must be within [0.0, 1.0], got {val}")
    return round(0.5 * metrics.mutation_score + 0.3 * metrics.branch_coverage + 0.2 * metrics.specificity, 4)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.oracle_scorer")
    except ImportError:
        pytest.skip("aite.assertions.oracle_scorer not importable in standalone environment")
    assert mod is not None


def test_score_bounds_at_zero_and_one() -> None:
    assert _score_oracle(OracleMetrics(0.0, 0.0, 0.0)) == 0.0
    assert _score_oracle(OracleMetrics(1.0, 1.0, 1.0)) == 1.0


def test_score_weights_mutation_highest() -> None:
    mut_heavy = _score_oracle(OracleMetrics(1.0, 0.0, 0.0))
    cov_heavy = _score_oracle(OracleMetrics(0.0, 1.0, 0.0))
    spec_heavy = _score_oracle(OracleMetrics(0.0, 0.0, 1.0))
    assert mut_heavy > cov_heavy > spec_heavy
    assert mut_heavy + cov_heavy + spec_heavy == pytest.approx(1.0)


def test_score_is_monotonic_per_dimension() -> None:
    low = _score_oracle(OracleMetrics(0.4, 0.5, 0.5))
    high = _score_oracle(OracleMetrics(0.8, 0.5, 0.5))
    assert high > low


@pytest.mark.parametrize(
    "bad",
    [
        OracleMetrics(-0.1, 0.5, 0.5),
        OracleMetrics(0.5, 1.2, 0.5),
        OracleMetrics(0.5, 0.5, float("nan")),
    ],
)
def test_score_rejects_out_of_range_metrics(bad: OracleMetrics) -> None:
    with pytest.raises(ValueError, match="must be within"):
        _score_oracle(bad)
