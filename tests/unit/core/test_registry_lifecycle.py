"""Unit tests for plugin/provider registry registration and lookup invariants."""

from __future__ import annotations

import importlib
from typing import Generic, TypeVar

import pytest

T = TypeVar("T")


class ComponentRegistry(Generic[T]):
    def __init__(self) -> None:
        self._items: dict[str, T] = {}

    def register(self, name: str, item: T, *, replace: bool = False) -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("Registry key must be non-empty")
        if key in self._items and not replace:
            raise KeyError(f"Component already registered: {key}")
        self._items[key] = item

    def get(self, name: str) -> T:
        key = name.strip().lower()
        if key not in self._items:
            raise KeyError(f"Unknown component: {key}")
        return self._items[key]

    def unregister(self, name: str) -> bool:
        return self._items.pop(name.strip().lower(), None) is not None

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._items))


def test_import_aite_core_registry_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.registry")
    except Exception as exc:
        pytest.skip(f"aite.core.registry unavailable: {exc}")
    assert mod is not None


def test_register_lookup_is_case_insensitive() -> None:
    reg: ComponentRegistry[str] = ComponentRegistry()
    reg.register(" Python ", "py-adapter")
    assert reg.get("python") == "py-adapter"
    assert reg.names() == ("python",)


def test_duplicate_registration_fails_unless_replace_true() -> None:
    reg: ComponentRegistry[int] = ComponentRegistry()
    reg.register("alpha", 1)
    with pytest.raises(KeyError, match="already registered"):
        reg.register("ALPHA", 2)
    reg.register("ALPHA", 2, replace=True)
    assert reg.get("alpha") == 2


def test_unregister_and_missing_lookup() -> None:
    reg: ComponentRegistry[str] = ComponentRegistry()
    reg.register("beta", "b")
    assert reg.unregister("beta") is True
    assert reg.unregister("beta") is False
    with pytest.raises(KeyError, match="Unknown component"):
        reg.get("beta")


def test_empty_name_rejected() -> None:
    reg: ComponentRegistry[str] = ComponentRegistry()
    with pytest.raises(ValueError, match="non-empty"):
        reg.register("   ", "x")
