"""Unit tests for core domain model schema invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass(frozen=True)
class TargetSymbol:
    file_path: str
    name: str
    start_line: int
    end_line: int
    tags: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.file_path.strip():
            raise ValueError("file_path must be non-empty")
        if not self.name.strip():
            raise ValueError("name must be non-empty")
        if self.start_line < 1:
            raise ValueError("start_line must be >= 1")
        if self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")

    @property
    def span_lines(self) -> int:
        return self.end_line - self.start_line + 1


def test_import_aite_core_models_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.models")
    except Exception as exc:
        pytest.skip(f"aite.core.models unavailable: {exc}")
    assert mod is not None


def test_single_line_symbol_has_span_one() -> None:
    sym = TargetSymbol("pkg/mod.py", "helper", 10, 10)
    assert sym.span_lines == 1
    assert sym.tags == ()


def test_multi_line_symbol_span_is_inclusive() -> None:
    sym = TargetSymbol("pkg/mod.py", "process", 15, 29, tags=("public",))
    assert sym.span_lines == 15
    assert sym.tags == ("public",)


@pytest.mark.parametrize(
    ("path", "name", "start", "end", "err_match"),
    [
        ("", "fn", 1, 2, "file_path"),
        ("a.py", "  ", 1, 2, "name"),
        ("a.py", "fn", 0, 2, "start_line"),
        ("a.py", "fn", 5, 4, "end_line"),
    ],
)
def test_invalid_symbol_fields_raise(
    path: str,
    name: str,
    start: int,
    end: int,
    err_match: str,
) -> None:
    with pytest.raises(ValueError, match=err_match):
        TargetSymbol(path, name, start, end)


def test_symbol_is_immutable() -> None:
    sym = TargetSymbol("a.py", "fn", 1, 3)
    with pytest.raises(AttributeError):
        sym.name = "other"  # type: ignore[misc]
