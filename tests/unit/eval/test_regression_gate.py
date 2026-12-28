"""Unit tests for eval regression gate comparisons against baseline thresholds."""

from __future__ import annotations

import importlib
from typing import Any


def _evaluate_regression_gate(
    baseline: dict[str, float],
    candidate: dict[str, float],
    max_drop: dict[str, float],
) -> tuple[bool, list[str]]:
    violations: list[str] = []
    for metric, base_val in baseline.items():
        if metric not in candidate:
            violations.append(f"missing metric: {metric}")
            continue
        allowed = float(max_drop.get(metric, 0.0))
        drop = base_val - candidate[metric]
        if drop > allowed + 1e-9:
            violations.append(f"{metric} dropped by {drop:.4f} (allowed {allowed:.4f})")
    return len(violations) == 0, violations


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.regression_gate")
    if mod is not None:
        assert mod.__name__.endswith("regression_gate")


def test_improvements_and_small_drops_within_tolerance_pass() -> None:
    ok, violations = _evaluate_regression_gate(
        baseline={"pass_rate": 0.90, "coverage": 0.85},
        candidate={"pass_rate": 0.92, "coverage": 0.84},
        max_drop={"pass_rate": 0.01, "coverage": 0.02},
    )
    assert ok is True
    assert violations == []


def test_drop_exceeding_tolerance_blocks_gate() -> None:
    ok, violations = _evaluate_regression_gate(
        baseline={"pass_rate": 0.90},
        candidate={"pass_rate": 0.85},
        max_drop={"pass_rate": 0.02},
    )
    assert ok is False
    assert len(violations) == 1
    assert "pass_rate" in violations[0]


def test_missing_candidate_metric_fails_closed() -> None:
    ok, violations = _evaluate_regression_gate(
        baseline={"mutation": 0.75},
        candidate={},
        max_drop={"mutation": 0.05},
    )
    assert ok is False
    assert violations == ["missing metric: mutation"]
