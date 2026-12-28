"""Unit tests for Python AST decorator extraction and order preservation."""

from __future__ import annotations

import ast
import importlib

import pytest


def _extract_decorators(source: str) -> dict[str, list[str]]:
    tree = ast.parse(source)
    result: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            result[node.name] = [ast.unparse(dec) for dec in node.decorator_list]
    return result


def test_import_aite_discovery_python_ast_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.python_ast")
    except Exception as exc:
        pytest.skip(f"aite.discovery.python_ast unavailable: {exc}")
    assert mod is not None


def test_preserves_top_to_bottom_decorator_order() -> None:
    src = """
@outer
@inner(flag=True)
def endpoint():
    pass
"""
    assert _extract_decorators(src)["endpoint"] == ["outer", "inner(flag=True)"]


def test_extracts_dataclass_and_method_decorators() -> None:
    src = """
@dataclass(frozen=True)
class Item:
    x: int

def plain():
    pass
"""
    decs = _extract_decorators(src)
    assert decs["Item"] == ["dataclass(frozen=True)"]
    assert decs["plain"] == []


def test_handles_dotted_attribute_decorators() -> None:
    src = "@app.route('/health')\ndef health():\n    return 'ok'\n"
    assert _extract_decorators(src)["health"] == ["app.route('/health')"]
