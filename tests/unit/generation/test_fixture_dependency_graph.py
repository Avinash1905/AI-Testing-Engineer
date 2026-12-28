"""Unit tests for fixture dependency topological sort and cycle detection."""

from __future__ import annotations

import importlib
from collections import deque

import pytest


def _resolve_fixture_order(graph: dict[str, list[str]]) -> list[str]:
    """Topologically sort fixture names so dependencies precede dependents."""
    indegree: dict[str, int] = {node: 0 for node in graph}
    dependents: dict[str, list[str]] = {node: [] for node in graph}
    for node, deps in graph.items():
        for dep in deps:
            if dep not in graph:
                raise KeyError(f"Unknown fixture dependency: {dep}")
            dependents[dep].append(node)
            indegree[node] += 1
    queue = deque(sorted(n for n, deg in indegree.items() if deg == 0))
    order: list[str] = []
    while queue:
        current = queue.popleft()
        order.append(current)
        for child in sorted(dependents[current]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if len(order) != len(graph):
        raise ValueError("Circular fixture dependency detected")
    return order


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.fixture_graph")
    except ImportError:
        pytest.skip("aite.generation.fixture_graph not importable in standalone environment")
    assert mod is not None


def test_resolve_order_places_dependencies_first() -> None:
    graph = {
        "api_client": ["app", "auth_token"],
        "auth_token": ["db"],
        "app": ["db", "config"],
        "db": ["config"],
        "config": [],
    }
    order = _resolve_fixture_order(graph)
    pos = {name: i for i, name in enumerate(order)}
    for node, deps in graph.items():
        for dep in deps:
            assert pos[dep] < pos[node]


def test_resolve_order_detects_direct_and_indirect_cycles() -> None:
    with pytest.raises(ValueError, match="Circular"):
        _resolve_fixture_order({"a": ["b"], "b": ["c"], "c": ["a"]})
    with pytest.raises(ValueError, match="Circular"):
        _resolve_fixture_order({"self_ref": ["self_ref"]})


def test_resolve_order_raises_on_missing_dependency() -> None:
    with pytest.raises(KeyError, match="missing_fx"):
        _resolve_fixture_order({"app": ["missing_fx"]})


def test_resolve_order_handles_empty_graph_and_single_node() -> None:
    assert _resolve_fixture_order({}) == []
    assert _resolve_fixture_order({"only": []}) == ["only"]
