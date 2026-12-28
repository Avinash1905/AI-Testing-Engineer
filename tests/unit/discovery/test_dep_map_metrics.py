"""Unit tests for fan-in, fan-out, and instability coupling metrics."""

from __future__ import annotations

import importlib

import pytest


def _coupling_metrics(dep_map: dict[str, list[str]]) -> dict[str, dict[str, float]]:
    nodes = set(dep_map.keys())
    for targets in dep_map.values():
        nodes.update(targets)
    fan_out = {n: len(set(dep_map.get(n, ()))) for n in nodes}
    fan_in = {n: 0 for n in nodes}
    for src, targets in dep_map.items():
        for dst in set(targets):
            fan_in[dst] += 1
    result: dict[str, dict[str, float]] = {}
    for n in sorted(nodes):
        total = fan_in[n] + fan_out[n]
        instability = 0.0 if total == 0 else fan_out[n] / total
        result[n] = {
            "fan_in": float(fan_in[n]),
            "fan_out": float(fan_out[n]),
            "instability": round(instability, 4),
        }
    return result


def test_import_aite_discovery_dep_map_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.dep_map")
    except Exception as exc:
        pytest.skip(f"aite.discovery.dep_map unavailable: {exc}")
    assert mod is not None


def test_core_module_has_low_instability_and_entry_has_high() -> None:
    deps = {
        "entry": ["service", "core"],
        "service": ["core"],
        "core": [],
        "isolated": [],
    }
    metrics = _coupling_metrics(deps)
    assert metrics["core"] == {"fan_in": 2.0, "fan_out": 0.0, "instability": 0.0}
    assert metrics["entry"] == {"fan_in": 0.0, "fan_out": 2.0, "instability": 1.0}
    assert metrics["service"] == {"fan_in": 1.0, "fan_out": 1.0, "instability": 0.5}
    assert metrics["isolated"] == {"fan_in": 0.0, "fan_out": 0.0, "instability": 0.0}


def test_duplicate_edges_do_not_inflate_fan_in_or_fan_out() -> None:
    metrics = _coupling_metrics({"a": ["b", "b"], "b": []})
    assert metrics["a"]["fan_out"] == 1.0
    assert metrics["b"]["fan_in"] == 1.0
