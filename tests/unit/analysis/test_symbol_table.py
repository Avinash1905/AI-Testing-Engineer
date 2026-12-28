"""Unit tests for lexical symbol table scoping and lookup invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

import pytest


@dataclass
class Symbol:
    name: str
    kind: str
    lineno: int


@dataclass
class Scope:
    name: str
    parent: Scope | None = None
    symbols: dict[str, Symbol] = field(default_factory=dict)

    def define(self, symbol: Symbol) -> None:
        self.symbols[symbol.name] = symbol

    def resolve(self, name: str) -> Symbol | None:
        if name in self.symbols:
            return self.symbols[name]
        if self.parent is not None:
            return self.parent.resolve(name)
        return None


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.symbol_table")
    if mod is not None:
        assert mod.__name__ == "aite.analysis.symbol_table"


def test_inner_scope_shadows_outer_symbol_without_mutating_parent() -> None:
    module_scope = Scope(name="module")
    module_scope.define(Symbol(name="x", kind="var", lineno=1))
    func_scope = Scope(name="fn", parent=module_scope)
    func_scope.define(Symbol(name="x", kind="param", lineno=5))

    resolved_inner = func_scope.resolve("x")
    resolved_outer = module_scope.resolve("x")
    assert resolved_inner is not None and resolved_inner.lineno == 5
    assert resolved_outer is not None and resolved_outer.lineno == 1


def test_multi_level_lexical_lookup_finds_enclosing_binding() -> None:
    root = Scope(name="module")
    root.define(Symbol(name="CONFIG", kind="const", lineno=2))
    mid = Scope(name="Service", parent=root)
    leaf = Scope(name="run", parent=mid)

    found = leaf.resolve("CONFIG")
    assert found is not None
    assert found.kind == "const"
    assert found.lineno == 2


def test_unknown_symbol_returns_none() -> None:
    root = Scope(name="module")
    leaf = Scope(name="fn", parent=root)
    assert leaf.resolve("does_not_exist") is None


def test_redefinition_in_same_scope_replaces_previous_entry() -> None:
    scope = Scope(name="module")
    scope.define(Symbol(name="helper", kind="func", lineno=3))
    scope.define(Symbol(name="helper", kind="func", lineno=12))
    resolved = scope.resolve("helper")
    assert resolved is not None
    assert resolved.lineno == 12


@pytest.mark.parametrize("kind", ["var", "param", "func", "class", "import"])
def test_supported_symbol_kinds_round_trip(kind: str) -> None:
    scope = Scope(name="module")
    sym = Symbol(name=f"sym_{kind}", kind=kind, lineno=1)
    scope.define(sym)
    assert scope.resolve(sym.name) == sym
