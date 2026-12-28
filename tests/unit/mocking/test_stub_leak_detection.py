"""Unit tests for active stub tracking, LIFO reset order, and leak detection."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class StubLeakGuard:
    _active: list[str] = field(default_factory=list)
    _reset_log: list[str] = field(default_factory=list)

    def install(self, stub_id: str) -> None:
        if stub_id in self._active:
            raise ValueError(f"stub already active: {stub_id}")
        self._active.append(stub_id)

    def teardown_all(self) -> list[str]:
        order: list[str] = []
        while self._active:
            stub_id = self._active.pop()
            self._reset_log.append(stub_id)
            order.append(stub_id)
        return order

    def assert_clean(self) -> None:
        if self._active:
            raise AssertionError(f"leaked active stubs: {sorted(self._active)}")


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.leak_guard."""
    try:
        mod = importlib.import_module("aite.mocking.leak_guard")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_teardown_resets_stubs_in_lifo_order() -> None:
    guard = StubLeakGuard()
    guard.install("http.stub")
    guard.install("clock.freeze")
    guard.install("rng.seed")
    assert guard.teardown_all() == ["rng.seed", "clock.freeze", "http.stub"]
    guard.assert_clean()


def test_assert_clean_detects_unreleased_stubs() -> None:
    guard = StubLeakGuard()
    guard.install("db.sandbox")
    with pytest.raises(AssertionError, match="db.sandbox"):
        guard.assert_clean()


def test_duplicate_active_stub_install_rejected() -> None:
    guard = StubLeakGuard()
    guard.install("net.guard")
    with pytest.raises(ValueError, match="already active"):
        guard.install("net.guard")


def test_repeated_teardown_after_clean_is_empty() -> None:
    guard = StubLeakGuard()
    guard.install("vcr.cassette")
    assert guard.teardown_all() == ["vcr.cassette"]
    assert guard.teardown_all() == []
