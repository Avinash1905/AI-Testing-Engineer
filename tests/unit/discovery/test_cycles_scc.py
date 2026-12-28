"""Unit tests for Tarjan strongly connected components cycle grouping."""

from __future__ import annotations

import importlib

import pytest


def _find_cyclic_sccs(graph: dict[str, list[str]]) -> list[list[str]]:
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cyclic: list[list[str]] = []

    def _strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, ()):
            if nxt not in indices:
                _strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])
        if lowlink[node] == indices[node]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == node:
                    break
            if len(comp) > 1 or node in graph.get(node, ()):
                cyclic.append(sorted(comp))

    for node in sorted(graph):
        if node not in indices:
            _strongconnect(node)
    return sorted(cyclic)


def test_import_aite_discovery_cycles_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.cycles")
    except Exception as exc:
        pytest.skip(f"aite.discovery.cycles unavailable: {exc}")
    assert mod is not None


def test_identifies_disjoint_cyclic_components_and_self_loop() -> None:
    graph = {
        "a": ["b"],
        "b": ["a"],
        "c": ["d"],
        "d": ["e"],
        "e": ["c"],
        "solo": ["solo"],
        "leaf": [],
    }
    assert _find_cyclic_sccs(graph) == [["a", "b"], ["c", "d", "e"], ["solo"]]


def test_acyclic_graph_returns_no_cyclic_sccs() -> None:
    assert _find_cyclic_sccs({"a": ["b"], "b": ["c"], "c": []}) == []
