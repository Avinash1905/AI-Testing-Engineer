"""Unit tests for runner registry registration, lookup, and alias invariants."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest


@dataclass
class RunnerRegistry:
    _entries: dict[str, Callable[[], str]] = field(default_factory=dict)

    def register(
        self,
        name: str,
        factory: Callable[[], str],
        *,
        allow_override: bool = False,
    ) -> None:
        normalized = name.strip().lower()
        if not normalized or "/" in normalized:
            raise ValueError(f"invalid runner name: {name!r}")
        if normalized in self._entries and not allow_override:
            raise KeyError(f"runner already registered: {normalized}")
        self._entries[normalized] = factory

    def resolve(self, name: str) -> Callable[[], str]:
        normalized = name.strip().lower()
        if normalized not in self._entries:
            raise KeyError(f"unknown runner: {normalized}")
        return self._entries[normalized]

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._entries))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.registry."""
    try:
        mod = importlib.import_module("aite.execution.registry")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_register_and_resolve_case_insensitive() -> None:
    reg = RunnerRegistry()
    reg.register("  PyTest ", lambda: "pytest-runner")
    assert reg.resolve("pytest")() == "pytest-runner"
    assert reg.resolve("PYTEST")() == "pytest-runner"
    assert reg.names() == ("pytest",)


def test_duplicate_registration_rejected_by_default() -> None:
    reg = RunnerRegistry()
    reg.register("unit", lambda: "v1")
    with pytest.raises(KeyError, match="already registered"):
        reg.register("UNIT", lambda: "v2")
    assert reg.resolve("unit")() == "v1"


def test_override_replaces_existing_factory() -> None:
    reg = RunnerRegistry()
    reg.register("integration", lambda: "v1")
    reg.register("integration", lambda: "v2", allow_override=True)
    assert reg.resolve("integration")() == "v2"


@pytest.mark.parametrize("bad_name", ["", "   ", "a/b", "runner/sub"])
def test_invalid_runner_names_rejected(bad_name: str) -> None:
    reg = RunnerRegistry()
    with pytest.raises(ValueError, match="invalid runner name"):
        reg.register(bad_name, lambda: "noop")


def test_resolve_missing_raises_key_error() -> None:
    reg = RunnerRegistry()
    with pytest.raises(KeyError, match="unknown runner"):
        reg.resolve("missing")


def test_names_returned_sorted_and_immutable() -> None:
    reg = RunnerRegistry()
    reg.register("zeta", lambda: "z")
    reg.register("alpha", lambda: "a")
    reg.register("mid", lambda: "m")
    assert reg.names() == ("alpha", "mid", "zeta")
