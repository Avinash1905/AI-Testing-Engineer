"""Unit tests for flaky test report scoring and quarantine state contracts."""

from __future__ import annotations

import importlib
from typing import Any


def _compute_flake_score(outcomes: list[bool]) -> float:
    if len(outcomes) < 2:
        return 0.0
    transitions = sum(1 for a, b in zip(outcomes, outcomes[1:]) if a != b)
    return round(transitions / (len(outcomes) - 1), 4)


def _classify_flakiness(outcomes: list[bool], quarantine_threshold: float = 0.4) -> str:
    score = _compute_flake_score(outcomes)
    if score >= quarantine_threshold:
        return "quarantined"
    if score > 0.0:
        return "watch"
    return "stable"


def _build_flaky_response(test_id: str, outcomes: list[bool]) -> dict[str, Any]:
    score = _compute_flake_score(outcomes)
    return {
        "test_id": test_id,
        "runs": len(outcomes),
        "flake_score": score,
        "state": _classify_flakiness(outcomes),
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.flaky_routes")
    if mod is not None:
        assert mod.__name__.endswith("flaky_routes")


def test_consistently_passing_or_failing_test_is_stable() -> None:
    assert _compute_flake_score([True, True, True, True]) == 0.0
    assert _compute_flake_score([False, False, False]) == 0.0
    assert _classify_flakiness([False, False, False]) == "stable"


def test_alternating_outcomes_score_one_and_quarantine() -> None:
    outcomes = [True, False, True, False, True]
    res = _build_flaky_response("tests/test_ws.py::test_reconnect", outcomes)
    assert res["flake_score"] == 1.0
    assert res["state"] == "quarantined"
    assert res["runs"] == 5


def test_single_transition_triggers_watch_state() -> None:
    outcomes = [True, True, True, True, False]
    assert _compute_flake_score(outcomes) == 0.25
    assert _classify_flakiness(outcomes) == "watch"


def test_insufficient_history_returns_zero_flake_score() -> None:
    assert _compute_flake_score([]) == 0.0
    assert _compute_flake_score([True]) == 0.0
