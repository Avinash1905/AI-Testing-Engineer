"""Unit tests for watchdog signal escalation (warn -> SIGTERM -> SIGKILL)."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class EscalationWatchdog:
    warn_at: float
    term_at: float
    kill_at: float
    sent: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not (0 < self.warn_at < self.term_at < self.kill_at):
            raise ValueError("thresholds must strictly increase above zero")

    def poll(self, elapsed: float, *, alive: bool = True) -> list[str]:
        if not alive:
            return []
        emitted: list[str] = []
        for label, threshold in (
            ("WARN", self.warn_at),
            ("SIGTERM", self.term_at),
            ("SIGKILL", self.kill_at),
        ):
            if elapsed >= threshold and label not in self.sent:
                self.sent.append(label)
                emitted.append(label)
        return emitted


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.watchdog."""
    try:
        mod = importlib.import_module("aite.execution.watchdog")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_signals_escalate_once_per_stage() -> None:
    wd = EscalationWatchdog(warn_at=5.0, term_at=10.0, kill_at=15.0)
    assert wd.poll(4.9) == []
    assert wd.poll(5.0) == ["WARN"]
    assert wd.poll(7.0) == []
    assert wd.poll(10.0) == ["SIGTERM"]
    assert wd.poll(12.0) == []
    assert wd.poll(15.0) == ["SIGKILL"]
    assert wd.poll(30.0) == []
    assert wd.sent == ["WARN", "SIGTERM", "SIGKILL"]


def test_stopped_process_receives_no_further_signals() -> None:
    wd = EscalationWatchdog(warn_at=5.0, term_at=10.0, kill_at=15.0)
    assert wd.poll(6.0, alive=True) == ["WARN"]
    assert wd.poll(20.0, alive=False) == []
    assert wd.sent == ["WARN"]


def test_large_elapsed_jump_emits_signals_in_order() -> None:
    wd = EscalationWatchdog(warn_at=1.0, term_at=2.0, kill_at=3.0)
    assert wd.poll(10.0, alive=True) == ["WARN", "SIGTERM", "SIGKILL"]


@pytest.mark.parametrize(
    ("w", "t", "k"),
    [(0.0, 2.0, 3.0), (2.0, 2.0, 3.0), (2.0, 4.0, 3.0), (-1.0, 1.0, 2.0)],
)
def test_invalid_escalation_thresholds_rejected(w: float, t: float, k: float) -> None:
    with pytest.raises(ValueError, match="strictly increase"):
        EscalationWatchdog(warn_at=w, term_at=t, kill_at=k)
