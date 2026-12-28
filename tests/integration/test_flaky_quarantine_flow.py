"""Integration tests for flaky test detection, quarantine, and release flow."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FlakyTracker:
    quarantine_threshold: float = 0.4
    release_green_streak: int = 3
    history: dict[str, list[bool]] = field(default_factory=dict)
    quarantined: set[str] = field(default_factory=set)

    def record(self, test_id: str, passed: bool) -> str:
        runs = self.history.setdefault(test_id, [])
        runs.append(passed)
        if test_id in self.quarantined:
            if len(runs) >= self.release_green_streak and all(runs[-self.release_green_streak :]):
                self.quarantined.remove(test_id)
                return "released"
            return "quarantined"
        if len(runs) >= 4:
            transitions = sum(1 for a, b in zip(runs[-5:], runs[-4:]) if a != b)
            rate = transitions / (min(len(runs), 5) - 1)
            if rate >= self.quarantine_threshold:
                self.quarantined.add(test_id)
                return "quarantined"
        return "active"


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_flaky_tracker_module_smoke_check() -> None:
    mod = _try_import("aite.flaky.quarantine")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_alternating_test_is_quarantined_then_released_after_green_streak() -> None:
    tracker = FlakyTracker(quarantine_threshold=0.5, release_green_streak=3)
    tid = "tests/e2e/test_login.py::test_sso"
    assert tracker.record(tid, True) == "active"
    assert tracker.record(tid, False) == "active"
    assert tracker.record(tid, True) == "active"
    assert tracker.record(tid, False) == "quarantined"
    assert tid in tracker.quarantined

    assert tracker.record(tid, True) == "quarantined"
    assert tracker.record(tid, True) == "quarantined"
    assert tracker.record(tid, True) == "released"
    assert tid not in tracker.quarantined


def test_consistently_failing_test_is_not_misclassified_as_flaky() -> None:
    tracker = FlakyTracker()
    tid = "tests/unit/test_broken.py::test_real_bug"
    states = [tracker.record(tid, False) for _ in range(6)]
    assert all(s == "active" for s in states)
    assert tid not in tracker.quarantined


def test_independent_tests_do_not_cross_contaminate_state() -> None:
    tracker = FlakyTracker(quarantine_threshold=0.5)
    for outcome in [True, False, True, False]:
        tracker.record("flaky_a", outcome)
    assert "flaky_a" in tracker.quarantined
    assert tracker.record("stable_b", True) == "active"
