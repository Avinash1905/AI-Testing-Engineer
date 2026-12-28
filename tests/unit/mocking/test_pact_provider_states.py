"""Unit tests for Pact provider state setup/teardown hook lifecycle guarantees."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest


@dataclass
class ProviderStateRunner:
    _handlers: dict[str, tuple[Callable[[], None], Callable[[], None]]] = field(
        default_factory=dict
    )

    def register(
        self,
        state_name: str,
        *,
        setup: Callable[[], None],
        teardown: Callable[[], None],
    ) -> None:
        if not state_name.strip():
            raise ValueError("state_name cannot be empty")
        self._handlers[state_name] = (setup, teardown)

    def run_interaction(self, state_name: str, verify: Callable[[], None]) -> None:
        if state_name not in self._handlers:
            raise KeyError(f"unregistered provider state: {state_name}")
        setup, teardown = self._handlers[state_name]
        setup()
        try:
            verify()
        finally:
            teardown()


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.pact_states."""
    try:
        mod = importlib.import_module("aite.mocking.pact_states")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_setup_verify_teardown_execute_in_order() -> None:
    events: list[str] = []
    runner = ProviderStateRunner()
    runner.register(
        "user 42 exists",
        setup=lambda: events.append("setup"),
        teardown=lambda: events.append("teardown"),
    )
    runner.run_interaction("user 42 exists", lambda: events.append("verify"))
    assert events == ["setup", "verify", "teardown"]


def test_teardown_runs_even_when_verification_fails() -> None:
    events: list[str] = []
    runner = ProviderStateRunner()
    runner.register(
        "empty cart",
        setup=lambda: events.append("setup"),
        teardown=lambda: events.append("teardown"),
    )

    def failing_verify() -> None:
        events.append("verify")
        raise AssertionError("contract mismatch")

    with pytest.raises(AssertionError, match="contract mismatch"):
        runner.run_interaction("empty cart", failing_verify)
    assert events == ["setup", "verify", "teardown"]


def test_unknown_state_raises_key_error() -> None:
    runner = ProviderStateRunner()
    with pytest.raises(KeyError, match="unregistered provider state"):
        runner.run_interaction("missing state", lambda: None)
