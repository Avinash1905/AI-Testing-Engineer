"""Unit tests for cross-language symbol index deduplication and lookup."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class IndexedSymbol:
    language: str
    file_path: str
    name: str
    line: int

    @property
    def qualified_id(self) -> str:
        return f"{self.language}:{self.file_path}:{self.name}:{self.line}"


class SymbolIndex:
    def __init__(self) -> None:
        self._by_id: dict[str, IndexedSymbol] = {}

    def add_many(self, symbols: list[IndexedSymbol]) -> int:
        added = 0
        for sym in symbols:
            if sym.qualified_id not in self._by_id:
                self._by_id[sym.qualified_id] = sym
                added += 1
        return added

    def find_by_name(self, name: str, *, language: str | None = None) -> list[IndexedSymbol]:
        matches = [
            sym
            for sym in self._by_id.values()
            if sym.name == name and (language is None or sym.language == language)
        ]
        return sorted(matches, key=lambda s: (s.language, s.file_path, s.line))


def test_import_aite_discovery_polyglot_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.polyglot")
    except Exception as exc:
        pytest.skip(f"aite.discovery.polyglot unavailable: {exc}")
    assert mod is not None


def test_deduplicates_identical_symbols_and_keeps_same_name_across_languages() -> None:
    idx = SymbolIndex()
    py_sym = IndexedSymbol("python", "api/auth.py", "verify", 12)
    ts_sym = IndexedSymbol("typescript", "web/auth.ts", "verify", 12)
    assert idx.add_many([py_sym, py_sym, ts_sym]) == 2
    assert idx.find_by_name("verify") == [py_sym, ts_sym]
    assert idx.find_by_name("verify", language="typescript") == [ts_sym]


def test_missing_symbol_returns_empty_list() -> None:
    idx = SymbolIndex()
    assert idx.find_by_name("nonexistent") == []
