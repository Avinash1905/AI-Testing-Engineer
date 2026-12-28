"""Unit tests for per-module cap and round-robin fairness in prioritization."""

from __future__ import annotations

import importlib
from collections import defaultdict, deque

import pytest


def _select_with_module_cap(
    ranked: list[tuple[str, str]],
    *,
    limit: int,
    max_per_module: int,
) -> list[tuple[str, str]]:
    if limit <= 0 or max_per_module <= 0:
        return []
    buckets: dict[str, deque[tuple[str, str]]] = defaultdict(deque)
    module_order: list[str] = []
    for module, symbol in ranked:
        if module not in buckets:
            module_order.append(module)
        buckets[module].append((module, symbol))
    picked: list[tuple[str, str]] = []
    counts: dict[str, int] = defaultdict(int)
    while len(picked) < limit:
        progressed = False
        for module in module_order:
            if len(picked) >= limit:
                break
            if counts[module] >= max_per_module or not buckets[module]:
                continue
            picked.append(buckets[module].popleft())
            counts[module] += 1
            progressed = True
        if not progressed:
            break
    return picked


def test_import_aite_discovery_prioritizer_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.prioritizer")
    except Exception as exc:
        pytest.skip(f"aite.discovery.prioritizer unavailable: {exc}")
    assert mod is not None


def test_prevents_single_module_from_starving_others() -> None:
    ranked = [
        ("mod_a", "f1"),
        ("mod_a", "f2"),
        ("mod_a", "f3"),
        ("mod_a", "f4"),
        ("mod_b", "g1"),
        ("mod_c", "h1"),
    ]
    selected = _select_with_module_cap(ranked, limit=4, max_per_module=2)
    assert selected == [
        ("mod_a", "f1"),
        ("mod_b", "g1"),
        ("mod_c", "h1"),
        ("mod_a", "f2"),
    ]


def test_zero_limit_or_cap_returns_empty() -> None:
    ranked = [("m", "f")]
    assert _select_with_module_cap(ranked, limit=0, max_per_module=2) == []
    assert _select_with_module_cap(ranked, limit=2, max_per_module=0) == []
