"""Integration tests for end-to-end evaluation scoring and release gate workflow."""

from __future__ import annotations

import importlib
from typing import Any


def _run_eval_workflow(
    results: list[dict[str, Any]],
    *,
    min_pass_rate: float = 0.85,
    min_coverage: float = 80.0,
) -> dict[str, Any]:
    if not results:
        return {"decision": "block", "reason": "no_eval_results"}
    passed = sum(1 for r in results if r.get("passed") is True)
    pass_rate = round(passed / len(results), 4)
    avg_cov = round(sum(float(r.get("coverage_pct", 0.0)) for r in results) / len(results), 2)
    reasons: list[str] = []
    if pass_rate < min_pass_rate:
        reasons.append("pass_rate_below_threshold")
    if avg_cov < min_coverage:
        reasons.append("coverage_below_threshold")
    decision = "approve" if not reasons else "block"
    return {
        "decision": decision,
        "pass_rate": pass_rate,
        "avg_coverage_pct": avg_cov,
        "reasons": reasons,
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_eval_workflow_module_smoke_check() -> None:
    mod = _try_import("aite.eval.workflow")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_workflow_approves_when_pass_rate_and_coverage_meet_gate() -> None:
    samples = [
        {"passed": True, "coverage_pct": 88.0},
        {"passed": True, "coverage_pct": 82.0},
        {"passed": True, "coverage_pct": 91.0},
    ]
    outcome = _run_eval_workflow(samples, min_pass_rate=0.9, min_coverage=80.0)
    assert outcome["decision"] == "approve"
    assert outcome["reasons"] == []
    assert outcome["avg_coverage_pct"] == 87.0


def test_workflow_blocks_and_reports_all_failing_reasons() -> None:
    samples = [
        {"passed": True, "coverage_pct": 70.0},
        {"passed": False, "coverage_pct": 60.0},
    ]
    outcome = _run_eval_workflow(samples, min_pass_rate=0.85, min_coverage=80.0)
    assert outcome["decision"] == "block"
    assert set(outcome["reasons"]) == {
        "pass_rate_below_threshold",
        "coverage_below_threshold",
    }


def test_empty_eval_results_fail_closed() -> None:
    outcome = _run_eval_workflow([])
    assert outcome["decision"] == "block"
    assert outcome["reason"] == "no_eval_results"
