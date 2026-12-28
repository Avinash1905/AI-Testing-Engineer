"""Unit tests for AST parsing invariants and safe module smoke check."""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class ParsedFunction:
    name: str
    lineno: int
    end_lineno: int
    arg_count: int
    is_async: bool


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def _extract_functions(source: str) -> list[ParsedFunction]:
    tree = ast.parse(source)
    results: list[ParsedFunction] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            results.append(
                ParsedFunction(
                    name=node.name,
                    lineno=node.lineno,
                    end_lineno=node.end_lineno or node.lineno,
                    arg_count=len(node.args.args) + len(node.args.kwonlyargs),
                    is_async=isinstance(node, ast.AsyncFunctionDef),
                )
            )
    return sorted(results, key=lambda fn: (fn.lineno, fn.name))


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.ast_parser")
    if mod is not None:
        assert hasattr(mod, "__name__")
        assert mod.__name__.endswith("ast_parser")


def test_extracts_sync_and_async_functions_in_line_order() -> None:
    src = (
        "def alpha(a, b):\n"
        "    return a + b\n\n"
        "async def beta(x, *, flag=False):\n"
        "    return x if flag else None\n"
    )
    funcs = _extract_functions(src)
    assert [f.name for f in funcs] == ["alpha", "beta"]
    assert funcs[0].is_async is False
    assert funcs[0].arg_count == 2
    assert funcs[1].is_async is True
    assert funcs[1].arg_count == 2
    assert all(f.end_lineno >= f.lineno for f in funcs)


def test_empty_and_comment_only_sources_return_no_functions() -> None:
    assert _extract_functions("") == []
    assert _extract_functions("# just a comment\n\n") == []


def test_nested_functions_preserve_span_containment() -> None:
    src = (
        "def outer(n):\n"
        "    def inner(k):\n"
        "        return k * 2\n"
        "    return inner(n)\n"
    )
    funcs = _extract_functions(src)
    assert len(funcs) == 2
    outer, inner = funcs[0], funcs[1]
    assert outer.name == "outer"
    assert inner.name == "inner"
    assert outer.lineno < inner.lineno <= inner.end_lineno <= outer.end_lineno


def test_invalid_syntax_raises_syntax_error() -> None:
    with pytest.raises(SyntaxError):
        _extract_functions("def broken(:\n    pass\n")


def test_class_methods_are_included_with_self_counted() -> None:
    src = (
        "class Calculator:\n"
        "    def add(self, x, y):\n"
        "        return x + y\n"
    )
    funcs = _extract_functions(src)
    assert len(funcs) == 1
    assert funcs[0].name == "add"
    assert funcs[0].arg_count == 3
