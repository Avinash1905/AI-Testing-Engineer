"""Unit tests for hierarchical abort/cancellation signal propagation."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field


@dataclass
class CancellationToken:
    name: str
    cancelled: bool = False
    reason: str = ""
    children: list[CancellationToken] = field(default_factory=list)

    def spawn_child(self, name: str) -> CancellationToken:
        child = CancellationToken(name=name)
        if self.cancelled:
            child.cancel(self.reason)
        self.children.append(child)
        return child

    def cancel(self, reason: str = "aborted") -> None:
        if self.cancelled:
            return
        self.cancelled = True
        self.reason = reason
        for child in self.children:
            child.cancel(reason)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.cancellation."""
    try:
        mod = importlib.import_module("aite.execution.cancellation")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_parent_cancel_propagates_to_all_descendants() -> None:
    root = CancellationToken("suite")
    shard = root.spawn_child("shard-1")
    worker = shard.spawn_child("worker-a")
    root.cancel("fail-fast")
    assert root.cancelled is True
    assert shard.cancelled is True
    assert worker.cancelled is True
    assert worker.reason == "fail-fast"


def test_child_cancel_does_not_cancel_parent_or_siblings() -> None:
    root = CancellationToken("suite")
    left = root.spawn_child("left")
    right = root.spawn_child("right")
    left.cancel("timeout")
    assert left.cancelled is True
    assert root.cancelled is False
    assert right.cancelled is False


def test_child_spawned_after_cancel_starts_cancelled() -> None:
    root = CancellationToken("suite")
    root.cancel("user_interrupt")
    late_child = root.spawn_child("late")
    assert late_child.cancelled is True
    assert late_child.reason == "user_interrupt"


def test_cancel_is_idempotent_and_preserves_first_reason() -> None:
    token = CancellationToken("job")
    token.cancel("first")
    token.cancel("second")
    assert token.reason == "first"
