"""Tests for assertion quality, mutation scoring, and evaluation metrics."""

from __future__ import annotations

import itertools
from typing import List

import pytest

from aite.eval.metrics import (
    assertion_density,
    composite_quality_score,
    evaluate_generated_code,
    mutation_score,
    syntax_valid_rate,
)


def test_syntax_valid_rate_and_invalid_snippet(sample_snippets: List[str]) -> None:
    assert syntax_valid_rate(sample_snippets) == 1.0
    mixed = [*sample_snippets, "def broken(: pass"]
    assert syntax_valid_rate(mixed) == pytest.approx(2 / 3, rel=1e-3)
    assert syntax_valid_rate([]) == 0.0


def test_assertion_density_counts_asserts(sample_snippets: List[str]) -> None:
    density = assertion_density(sample_snippets)
    assert density == pytest.approx(1.5, rel=1e-3)


def test_mutation_score_bounds_and_validation() -> None:
    assert mutation_score(8, 2) == 0.8
    assert mutation_score(0, 0) == 0.0
    assert mutation_score(7, 2, timeout=1) == 0.8
    with pytest.raises(ValueError):
        mutation_score(-1, 2)


def test_combinatorial_composite_score_monotonic() -> None:
    low = composite_quality_score(
        syntax_validity=0.5,
        assertions_per_test=0.5,
        mutation=0.3,
        coverage_pct=40.0,
        flake=0.5,
    )
    high = composite_quality_score(
        syntax_validity=1.0,
        assertions_per_test=2.5,
        mutation=0.95,
        coverage_pct=95.0,
        flake=0.0,
    )
    assert 0.0 <= low < high <= 100.0

    for syn, mut in itertools.product([0.0, 0.5, 1.0], [0.0, 0.5, 1.0]):
        score = composite_quality_score(
            syntax_validity=syn,
            assertions_per_test=1.0,
            mutation=mut,
            coverage_pct=75.0,
            flake=0.1,
        )
        assert 0.0 <= score <= 100.0


def test_evaluate_generated_code_returns_scorecard(sample_snippets: List[str]) -> None:
    card = evaluate_generated_code(
        sample_snippets,
        killed_mutants=9,
        survived_mutants=1,
        coverage_pct=88.0,
        outcomes=[True, True, True],
    )
    assert card.mutation_score == 0.9
    assert card.flake_rate == 0.0
    assert card.composite_score >= 80.0
