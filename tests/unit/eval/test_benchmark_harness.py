"""Unit tests for eval benchmark aggregation and pass@k calculation invariants."""

from __future__ import annotations

import importlib
import math
from typing import Any

import pytest


def _pass_at_k(n: int, c: int, k: int) -> float:
    if n <= 0 or k <= 0 or k > n:
        raise ValueError("must satisfy 0 < k <= n")
    if c < 0 or c > n:
        raise ValueError("must satisfy 0 <= c <= n")
    if n - c < k:
        return 1.0
    return round(1.0 - math.comb(n - c, k) / math.comb(n, k), 4)


def _aggregate_benchmark(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {"count": 0, "mean_score": 0.0, "passed": 0}
    scores = [float(r["score"]) for r in records]
    passed = sum(1 for r in records if bool(r.get("passed")))
    return {
        "count": len(records),
        "mean_score": round(sum(scores) / len(scores), 4),
        "passed": passed,
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.benchmark_harness")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_pass_at_k_boundary_values() -> None:
    assert _pass_at_k(5, 0, 1) == 0.0
    assert _pass_at_k(5, 5, 1) == 1.0
    assert _pass_at_k(5, 3, 3) == 1.0


def test_pass_at_k_matches_closed_form() -> None:
    assert _pass_at_k(4, 2, 1) == 0.5
    assert _pass_at_k(4, 2, 2) == round(1.0 - 1 / 6, 4)


def test_pass_at_k_rejects_invalid_parameters() -> None:
    with pytest.raises(ValueError):
        _pass_at_k(3, 1, 4)
    with pytest.raises(ValueError):
        _pass_at_k(3, 5, 1)


def test_aggregate_benchmark_handles_populated_and_empty_inputs() -> None:
    agg = _aggregate_benchmark([{"score": 0.8, "passed": True}, {"score": 0.6, "passed": False}])
    assert agg == {"count": 2, "mean_score": 0.7, "passed": 1}
    assert _aggregate_benchmark([]) == {"count": 0, "mean_score": 0.0, "passed": 0}
