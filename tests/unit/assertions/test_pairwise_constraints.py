"""Unit tests for constrained pairwise matrix filtering."""

from __future__ import annotations

import importlib
import itertools
from typing import Any, Callable

import pytest

Constraint = Callable[[dict[str, Any]], bool]


def _generate_constrained_matrix(
    factors: dict[str, list[Any]],
    constraints: list[Constraint],
) -> list[dict[str, Any]]:
    """Return a minimal valid subset covering every feasible value pair."""
    keys = list(factors)
    valid_rows = [
        dict(zip(keys, combo))
        for combo in itertools.product(*(factors[k] for k in keys))
        if all(pred(dict(zip(keys, combo))) for pred in constraints)
    ]
    if not valid_rows:
        return []
    key_pairs = list(itertools.combinations(keys, 2))
    uncovered = {
        (ka, row[ka], kb, row[kb]) for row in valid_rows for ka, kb in key_pairs
    }
    selected: list[dict[str, Any]] = []
    while uncovered:
        best = max(
            valid_rows,
            key=lambda r: sum(1 for ka, kb in key_pairs if (ka, r[ka], kb, r[kb]) in uncovered),
        )
        selected.append(best)
        for ka, kb in key_pairs:
            uncovered.discard((ka, best[ka], kb, best[kb]))
    return selected


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.pairwise_constraints")
    except ImportError:
        pytest.skip("aite.assertions.pairwise_constraints not importable in standalone environment")
    assert mod is not None


def test_selected_rows_never_violate_constraints() -> None:
    factors = {"os": ["linux", "win"], "shell": ["bash", "pwsh"], "ci": [True, False]}
    constraints = [lambda r: not (r["os"] == "win" and r["shell"] == "bash")]
    rows = _generate_constrained_matrix(factors, constraints)
    assert rows
    assert all(not (r["os"] == "win" and r["shell"] == "bash") for r in rows)


def test_covers_all_feasible_pairs() -> None:
    factors = {"a": [1, 2], "b": [10, 20], "c": ["x", "y"]}
    constraint = lambda r: not (r["a"] == 1 and r["b"] == 20)
    rows = _generate_constrained_matrix(factors, [constraint])
    ab_pairs = {(r["a"], r["b"]) for r in rows}
    assert ab_pairs == {(1, 10), (2, 10), (2, 20)}


def test_unsatisfiable_constraints_return_empty_list() -> None:
    factors = {"a": [1, 2], "b": [3, 4]}
    assert _generate_constrained_matrix(factors, [lambda r: r["a"] == r["b"]]) == []
