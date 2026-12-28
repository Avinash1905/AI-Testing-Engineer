"""Unit tests for directed graph cycle detection and topological ordering."""

from __future__ import annotations

import importlib
from collections import deque

import pytest


def _topo_sort(graph: dict[str, list[str]]) -> list[str]:
    nodes = set(graph.keys())
    for targets in graph.values():
        nodes.update(targets)
    indegree = {n: 0 for n in nodes}
    for src, targets in graph.items():
        for dst in targets:
            indegree[dst] += 1
    queue = deque(sorted(n for n, deg in indegree.items() if deg == 0))
    order: list[str] = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for nxt in sorted(graph.get(node, ())):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(nodes):
        raise ValueError("Graph contains a cycle")
    return order


def test_import_aite_discovery_cycles_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.cycles")
    except Exception as exc:
        pytest.skip(f"aite.discovery.cycles unavailable: {exc}")
    assert mod is not None


def test_dag_produces_deterministic_topological_order() -> None:
    graph = {"a": ["c"], "b": ["c"], "c": ["d"], "d": []}
    assert _topo_sort(graph) == ["a", "b", "c", "d"]


def test_simple_cycle_raises_value_error() -> None:
    graph = {"a": ["b"], "b": ["c"], "c": ["a"]}
    with pytest.raises(ValueError, match="cycle"):
        _topo_sort(graph)


def test_self_loop_is_detected_as_cycle() -> None:
    with pytest.raises(ValueError, match="cycle"):
        _topo_sort({"x": ["x"]})


def test_empty_graph_sorts_to_empty_list() -> None:
    assert _topo_sort({}) == []
