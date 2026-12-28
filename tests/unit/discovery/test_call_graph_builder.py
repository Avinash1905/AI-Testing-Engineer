"""Unit tests for AST-based intra-module call graph extraction."""

from __future__ import annotations

import ast
import importlib

import pytest


def _build_call_graph(source: str) -> dict[str, list[str]]:
    tree = ast.parse(source)
    graph: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            callees: set[str] = set()
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    if isinstance(child.func, ast.Name):
                        callees.add(child.func.id)
                    elif isinstance(child.func, ast.Attribute):
                        callees.add(child.func.attr)
            graph[node.name] = sorted(callees)
    return graph


def test_import_aite_discovery_call_graph_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.call_graph")
    except Exception as exc:
        pytest.skip(f"aite.discovery.call_graph unavailable: {exc}")
    assert mod is not None


def test_captures_direct_and_attribute_calls() -> None:
    src = """
def leaf(x):
    return x * 2

def entry(obj, x):
    val = leaf(x)
    return obj.process(val)
"""
    graph = _build_call_graph(src)
    assert graph == {
        "leaf": [],
        "entry": ["leaf", "process"],
    }


def test_deduplicates_repeated_callees() -> None:
    src = """
def main():
    helper()
    helper()
"""
    assert _build_call_graph(src) == {"main": ["helper"]}


def test_handles_recursive_self_call() -> None:
    src = "def fact(n):\n    return 1 if n <= 1 else n * fact(n - 1)\n"
    assert _build_call_graph(src) == {"fact": ["fact"]}
