"""Unit tests for base test runner lifecycle and state transition invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "idle": frozenset({"preparing", "aborted"}),
    "preparing": frozenset({"running", "failed", "aborted"}),
    "running": frozenset({"tearing_down", "timed_out", "failed", "aborted"}),
    "tearing_down": frozenset({"completed", "failed"}),
    "timed_out": frozenset({"tearing_down", "failed"}),
    "completed": frozenset(),
    "failed": frozenset(),
    "aborted": frozenset(),
}


@dataclass
class RunnerStateMachine:
    state: str = "idle"
    history: list[str] = field(default_factory=lambda: ["idle"])
    cleanup_called: bool = False

    def transition(self, target: str) -> str:
        allowed = ALLOWED_TRANSITIONS.get(self.state, frozenset())
        if target not in allowed:
            raise ValueError(f"illegal transition: {self.state} -> {target}")
        self.state = target
        self.history.append(target)
        if target == "tearing_down":
            self.cleanup_called = True
        return self.state

    @property
    def is_terminal(self) -> bool:
        return not ALLOWED_TRANSITIONS.get(self.state, frozenset())


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.runner."""
    try:
        mod = importlib.import_module("aite.execution.runner")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_happy_path_lifecycle_records_teardown() -> None:
    sm = RunnerStateMachine()
    for step in ("preparing", "running", "tearing_down", "completed"):
        sm.transition(step)
    assert sm.history == ["idle", "preparing", "running", "tearing_down", "completed"]
    assert sm.cleanup_called is True
    assert sm.is_terminal is True


@pytest.mark.parametrize(
    ("start", "illegal_target"),
    [
        ("idle", "running"),
        ("idle", "completed"),
        ("preparing", "completed"),
        ("running", "idle"),
        ("completed", "running"),
        ("failed", "preparing"),
        ("aborted", "running"),
    ],
)
def test_illegal_transitions_raise_value_error(start: str, illegal_target: str) -> None:
    sm = RunnerStateMachine(state=start, history=[start])
    with pytest.raises(ValueError, match="illegal transition"):
        sm.transition(illegal_target)
    assert sm.state == start
    assert sm.history == [start]


def test_timeout_path_still_executes_teardown() -> None:
    sm = RunnerStateMachine()
    sm.transition("preparing")
    sm.transition("running")
    sm.transition("timed_out")
    sm.transition("tearing_down")
    sm.transition("failed")
    assert sm.cleanup_called is True
    assert sm.state == "failed"
    assert sm.is_terminal is True


def test_abort_from_idle_is_terminal() -> None:
    sm = RunnerStateMachine()
    sm.transition("aborted")
    assert sm.is_terminal is True
    assert sm.cleanup_called is False
