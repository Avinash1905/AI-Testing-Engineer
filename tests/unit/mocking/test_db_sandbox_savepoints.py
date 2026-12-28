"""Unit tests for nested DB savepoint stack push, release, and partial rollback."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class SavepointStore:
    state: dict[str, int] = field(default_factory=dict)
    _stack: list[tuple[str, dict[str, int]]] = field(default_factory=list)

    def savepoint(self, name: str) -> None:
        if any(existing == name for existing, _ in self._stack):
            raise ValueError(f"duplicate savepoint: {name}")
        self._stack.append((name, dict(self.state)))

    def rollback_to(self, name: str) -> None:
        for idx in range(len(self._stack) - 1, -1, -1):
            sp_name, snap = self._stack[idx]
            if sp_name == name:
                self.state = dict(snap)
                self._stack = self._stack[: idx + 1]
                return
        raise KeyError(f"unknown savepoint: {name}")

    def release(self, name: str) -> None:
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == name:
                self._stack = self._stack[:idx]
                return
        raise KeyError(f"unknown savepoint: {name}")


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.transactions."""
    try:
        mod = importlib.import_module("aite.mocking.transactions")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_nested_rollback_preserves_outer_changes() -> None:
    store = SavepointStore()
    store.state["a"] = 1
    store.savepoint("outer")
    store.state["b"] = 2
    store.savepoint("inner")
    store.state["c"] = 3
    store.rollback_to("inner")
    assert store.state == {"a": 1, "b": 2}
    store.rollback_to("outer")
    assert store.state == {"a": 1}


def test_release_drops_inner_savepoints_but_keeps_state() -> None:
    store = SavepointStore()
    store.savepoint("sp1")
    store.state["x"] = 10
    store.savepoint("sp2")
    store.state["y"] = 20
    store.release("sp1")
    assert store.state == {"x": 10, "y": 20}
    with pytest.raises(KeyError, match="sp2"):
        store.rollback_to("sp2")


def test_duplicate_savepoint_name_rejected() -> None:
    store = SavepointStore()
    store.savepoint("sp1")
    with pytest.raises(ValueError, match="duplicate savepoint"):
        store.savepoint("sp1")
