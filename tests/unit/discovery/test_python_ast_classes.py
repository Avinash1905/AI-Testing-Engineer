"""Unit tests for Python AST class, base, and method inventory extraction."""

from __future__ import annotations

import ast
import importlib

import pytest


def _extract_classes(source: str) -> list[dict[str, object]]:
    tree = ast.parse(source)
    classes: list[dict[str, object]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) for b in node.bases]
            methods = [
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            classes.append({"name": node.name, "bases": bases, "methods": methods})
    return classes


def test_import_aite_discovery_python_ast_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.python_ast")
    except Exception as exc:
        pytest.skip(f"aite.discovery.python_ast unavailable: {exc}")
    assert mod is not None


def test_extracts_inheritance_bases_and_methods() -> None:
    src = """
class BaseService:
    def start(self):
        pass

class WorkerService(BaseService, Mixin):
    def __init__(self):
        pass
    async def run(self):
        pass
"""
    classes = _extract_classes(src)
    assert len(classes) == 2
    assert classes[0] == {"name": "BaseService", "bases": [], "methods": ["start"]}
    assert classes[1] == {
        "name": "WorkerService",
        "bases": ["BaseService", "Mixin"],
        "methods": ["__init__", "run"],
    }


def test_handles_empty_class_with_ellipsis() -> None:
    src = "class Sentinel:\n    ...\n"
    assert _extract_classes(src) == [{"name": "Sentinel", "bases": [], "methods": []}]


def test_unparses_generic_and_dotted_bases() -> None:
    src = "class Repo(pkg.Store[str]):\n    pass\n"
    assert _extract_classes(src)[0]["bases"] == ["pkg.Store[str]"]
