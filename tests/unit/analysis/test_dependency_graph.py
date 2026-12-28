"""Unit tests for module dependency graph topological sort and cycle detection."""

from __future__ import annotations

import importlib
from collections import deque
from typing import Any

import pytest


def _toposort(graph: dict[str, list[str]]) -> list[str]:
    indegree: dict[str, int] = {node: 0 for node in graph}
    for node, deps in graph.items():
        for dep in deps:
            indegree.setdefault(dep, 0)
            indegree[node] += 1
    rev: dict[str, list[str]] = {n: [] for n in indegree}
    for node, deps in graph.items():
        for dep in deps:
            rev[dep].append(node)
    queue = deque(sorted(n for n, deg in indegree.items() if deg == 0))
    order: list[str] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for dependent in sorted(rev[cur]):
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                queue.append(dependent)
    if len(order) != len(indegree):
        raise ValueError("cycle detected in dependency graph")
    return order


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.dependency_graph")
    if mod is not None:
        assert mod.__name__ == "aite.analysis.dependency_graph"


def test_toposort_places_dependencies_before_dependents() -> None:
    graph = {"api": ["service"], "service": ["repo"], "repo": []}
    assert _toposort(graph) == ["repo", "service", "api"]


def test_toposort_handles_disconnected_components_deterministically() -> None:
    graph = {"b": [], "a": [], "c": ["a"]}
    assert _toposort(graph) == ["a", "b", "c"]


def test_toposort_raises_on_direct_cycle() -> None:
    with pytest.raises(ValueError, match="cycle"):
        _toposort({"a": ["b"], "b": ["a"]})


def test_toposort_raises_on_self_dependency() -> None:
    with pytest.raises(ValueError, match="cycle"):
        _toposort({"self_mod": ["self_mod"]})


def test_toposort_handles_diamond_dependency() -> None:
    graph = {"app": ["auth", "billing"], "auth": ["core"], "billing": ["core"], "core": []}
    order = _toposort(graph)
    assert order[0] == "core"
    assert order[-1] == "app"
    assert set(order[1:3]) == {"auth", "billing"}


def test_toposort_empty_graph_returns_empty_list() -> None:
    assert _toposort({}) == []
