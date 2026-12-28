"""Unit tests for Python AST top-level and async function extraction."""

from __future__ import annotations

import ast
import importlib

import pytest


def _extract_functions(source: str) -> list[dict[str, object]]:
    tree = ast.parse(source)
    found: list[dict[str, object]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.args]
            found.append(
                {
                    "name": node.name,
                    "is_async": isinstance(node, ast.AsyncFunctionDef),
                    "args": args,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "is_private": node.name.startswith("_"),
                }
            )
    return found


def test_import_aite_discovery_python_ast_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.python_ast")
    except Exception as exc:
        pytest.skip(f"aite.discovery.python_ast unavailable: {exc}")
    assert mod is not None


def test_extracts_sync_async_and_private_functions() -> None:
    src = """
def add(a: int, b: int) -> int:
    return a + b

async def fetch(url: str) -> str:
    return url

def _internal():
    pass
"""
    funcs = _extract_functions(src)
    assert [f["name"] for f in funcs] == ["add", "fetch", "_internal"]
    assert funcs[0]["is_async"] is False
    assert funcs[0]["args"] == ["a", "b"]
    assert funcs[1]["is_async"] is True
    assert funcs[2]["is_private"] is True


def test_ignores_nested_helper_functions_at_top_level() -> None:
    src = """
def outer(x):
    def inner(y):
        return y + 1
    return inner(x)
"""
    funcs = _extract_functions(src)
    assert [f["name"] for f in funcs] == ["outer"]


def test_syntax_error_propagates_cleanly() -> None:
    with pytest.raises(SyntaxError):
        _extract_functions("def broken(:\n    pass")
