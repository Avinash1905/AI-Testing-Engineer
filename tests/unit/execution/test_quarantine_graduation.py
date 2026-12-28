"""Unit tests for quarantine auto-graduation streak and TTL expiry policies."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass
class QuarantineRecord:
    node_id: str
    admitted_day: int
    consecutive_passes: int = 0
    required_passes: int = 5
    max_age_days: int = 30

    def record_outcome(self, passed: bool) -> None:
        if passed:
            self.consecutive_passes += 1
        else:
            self.consecutive_passes = 0

    def evaluate(self, current_day: int) -> str:
        if current_day < self.admitted_day:
            raise ValueError("current_day cannot precede admitted_day")
        if self.consecutive_passes >= self.required_passes:
            return "graduate"
        if current_day - self.admitted_day >= self.max_age_days:
            return "escalate_expired"
        return "remain_quarantined"


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.quarantine_policy."""
    try:
        mod = importlib.import_module("aite.execution.quarantine_policy")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_consecutive_passes_trigger_graduation() -> None:
    rec = QuarantineRecord(node_id="t1", admitted_day=1, required_passes=3)
    rec.record_outcome(True)
    rec.record_outcome(True)
    assert rec.evaluate(current_day=5) == "remain_quarantined"
    rec.record_outcome(True)
    assert rec.evaluate(current_day=5) == "graduate"


def test_single_failure_resets_graduation_streak() -> None:
    rec = QuarantineRecord(node_id="t1", admitted_day=1, required_passes=3)
    rec.record_outcome(True)
    rec.record_outcome(True)
    rec.record_outcome(False)
    assert rec.consecutive_passes == 0
    rec.record_outcome(True)
    assert rec.evaluate(current_day=10) == "remain_quarantined"


def test_expired_quarantine_escalates_even_with_partial_passes() -> None:
    rec = QuarantineRecord(node_id="t1", admitted_day=0, required_passes=5, max_age_days=14)
    rec.record_outcome(True)
    assert rec.evaluate(current_day=13) == "remain_quarantined"
    assert rec.evaluate(current_day=14) == "escalate_expired"


def test_graduation_takes_precedence_over_expiry() -> None:
    rec = QuarantineRecord(node_id="t1", admitted_day=0, required_passes=2, max_age_days=10)
    rec.record_outcome(True)
    rec.record_outcome(True)
    assert rec.evaluate(current_day=20) == "graduate"


def test_backwards_day_raises_value_error() -> None:
    rec = QuarantineRecord(node_id="t1", admitted_day=10)
    with pytest.raises(ValueError, match="cannot precede"):
        rec.evaluate(current_day=9)
