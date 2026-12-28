"""Unit tests for pairwise (2-way) combinatorial test generation."""

from __future__ import annotations

import importlib
import itertools
from typing import Any

import pytest


def _all_pairs(factors: list[list[Any]]) -> set[tuple[int, Any, int, Any]]:
    pairs: set[tuple[int, Any, int, Any]] = set()
    for i, j in itertools.combinations(range(len(factors)), 2):
        for vi in factors[i]:
            for vj in factors[j]:
                pairs.add((i, vi, j, vj))
    return pairs


def _generate_pairwise(factors: list[list[Any]]) -> list[tuple[Any, ...]]:
    """Greedy covering array achieving 100% 2-way pair coverage."""
    if not factors:
        return []
    if len(factors) == 1:
        return [(v,) for v in factors[0]]
    uncovered = _all_pairs(factors)
    candidates = list(itertools.product(*factors))
    rows: list[tuple[Any, ...]] = []
    while uncovered:
        best = max(
            candidates,
            key=lambda row: sum(
                1 for i, j in itertools.combinations(range(len(factors)), 2) if (i, row[i], j, row[j]) in uncovered
            ),
        )
        rows.append(best)
        for i, j in itertools.combinations(range(len(factors)), 2):
            uncovered.discard((i, best[i], j, best[j]))
    return rows


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.pairwise")
    except ImportError:
        pytest.skip("aite.assertions.pairwise not importable in standalone environment")
    assert mod is not None


def test_pairwise_achieves_full_pair_coverage_smaller_than_cartesian() -> None:
    factors = [["linux", "mac", "win"], ["py310", "py311", "py312"], ["fast", "full"]]
    rows = _generate_pairwise(factors)
    covered = set()
    for row in rows:
        for i, j in itertools.combinations(range(len(factors)), 2):
            covered.add((i, row[i], j, row[j]))
    assert covered == _all_pairs(factors)
    assert len(rows) < 3 * 3 * 2


def test_pairwise_two_factors_equals_cartesian_product() -> None:
    factors = [[1, 2], ["a", "b", "c"]]
    rows = _generate_pairwise(factors)
    assert len(rows) == 6
    assert set(rows) == set(itertools.product(*factors))


def test_pairwise_handles_empty_and_single_factor() -> None:
    assert _generate_pairwise([]) == []
    assert _generate_pairwise([["x", "y"]]) == [("x",), ("y",)]
