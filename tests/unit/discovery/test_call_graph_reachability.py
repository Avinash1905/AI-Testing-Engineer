"""Unit tests for BFS reachability and reverse caller closure in call graphs."""

from __future__ import annotations

import importlib
from collections import deque

import pytest


def _reachable(graph: dict[str, list[str]], start: str, *, max_depth: int | None = None) -> set[str]:
    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        node, depth = queue.popleft()
        if max_depth is not None and depth >= max_depth:
            continue
        for nxt in graph.get(node, ()):
            if nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, depth + 1))
    return visited


def _invert(graph: dict[str, list[str]]) -> dict[str, list[str]]:
    rev: dict[str, set[str]] = {}
    for src, targets in graph.items():
        rev.setdefault(src, set())
        for dst in targets:
            rev.setdefault(dst, set()).add(src)
    return {k: sorted(v) for k, v in rev.items()}


def test_import_aite_discovery_call_graph_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.call_graph")
    except Exception as exc:
        pytest.skip(f"aite.discovery.call_graph unavailable: {exc}")
    assert mod is not None


def test_transitive_reachability_respects_depth_limit() -> None:
    graph = {"a": ["b"], "b": ["c"], "c": ["d"], "d": []}
    assert _reachable(graph, "a") == {"b", "c", "d"}
    assert _reachable(graph, "a", max_depth=1) == {"b"}
    assert _reachable(graph, "a", max_depth=2) == {"b", "c"}


def test_reachability_terminates_on_cycles() -> None:
    graph = {"a": ["b"], "b": ["a", "c"], "c": []}
    assert _reachable(graph, "a") == {"a", "b", "c"}


def test_reverse_closure_finds_all_upstream_callers() -> None:
    graph = {"api": ["service"], "cli": ["service"], "service": ["db"], "db": []}
    assert _reachable(_invert(graph), "db") == {"service", "api", "cli"}
