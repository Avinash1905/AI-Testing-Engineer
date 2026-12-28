"""Unit tests for LIFO resource teardown ordering and error aggregation."""

from __future__ import annotations

import importlib
from typing import Callable

import pytest


class LifecycleStack:
    """Minimal resource lifecycle runner guaranteeing reverse-order teardown."""

    def __init__(self) -> None:
        self._teardowns: list[tuple[str, Callable[[], None]]] = []

    def register(self, name: str, teardown: Callable[[], None]) -> None:
        self._teardowns.append((name, teardown))

    def close_all(self) -> list[tuple[str, Exception]]:
        errors: list[tuple[str, Exception]] = []
        while self._teardowns:
            name, fn = self._teardowns.pop()
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                errors.append((name, exc))
        return errors


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.lifecycle")
    except ImportError:
        pytest.skip("aite.generation.lifecycle not importable in standalone environment")
    assert mod is not None


def test_teardown_executes_in_strict_lifo_order() -> None:
    log: list[str] = []
    stack = LifecycleStack()
    for resource in ("db", "cache", "worker"):
        stack.register(resource, lambda r=resource: log.append(r))
    errors = stack.close_all()
    assert errors == []
    assert log == ["worker", "cache", "db"]


def test_teardown_continues_after_individual_failure() -> None:
    log: list[str] = []
    stack = LifecycleStack()
    stack.register("db", lambda: log.append("db"))

    def _boom() -> None:
        log.append("broker")
        raise RuntimeError("close failed")

    stack.register("broker", _boom)
    stack.register("api", lambda: log.append("api"))
    errors = stack.close_all()
    assert log == ["api", "broker", "db"]
    assert len(errors) == 1
    assert errors[0][0] == "broker"
    assert isinstance(errors[0][1], RuntimeError)


def test_close_all_is_idempotent() -> None:
    calls = 0
    stack = LifecycleStack()

    def _inc() -> None:
        nonlocal calls
        calls += 1

    stack.register("once", _inc)
    stack.close_all()
    stack.close_all()
    assert calls == 1


def test_empty_stack_closes_cleanly() -> None:
    assert LifecycleStack().close_all() == []
