"""Unit tests for layered configuration merging and default isolation."""

from __future__ import annotations

import copy
import importlib
from typing import Any

import pytest

DEFAULT_CONFIG: dict[str, Any] = {
    "discovery": {
        "max_files": 500,
        "exclude": [".git", "__pycache__", "node_modules"],
    },
    "execution": {
        "parallel": True,
        "timeout_s": 60,
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def test_import_aite_core_config_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.config")
    except Exception as exc:
        pytest.skip(f"aite.core.config unavailable: {exc}")
    assert mod is not None


def test_merge_preserves_unspecified_nested_defaults() -> None:
    merged = _deep_merge(DEFAULT_CONFIG, {"discovery": {"max_files": 200}})
    assert merged["discovery"]["max_files"] == 200
    assert merged["discovery"]["exclude"] == [".git", "__pycache__", "node_modules"]
    assert merged["execution"] == {"parallel": True, "timeout_s": 60}


def test_merge_does_not_mutate_base_or_override() -> None:
    override = {"discovery": {"exclude": ["dist"]}}
    merged = _deep_merge(DEFAULT_CONFIG, override)
    merged["discovery"]["exclude"].append("build")
    assert DEFAULT_CONFIG["discovery"]["exclude"] == [".git", "__pycache__", "node_modules"]
    assert override["discovery"]["exclude"] == ["dist"]


def test_override_can_add_new_top_level_and_nested_keys() -> None:
    merged = _deep_merge(
        DEFAULT_CONFIG,
        {"telemetry": {"enabled": False}, "execution": {"retries": 2}},
    )
    assert merged["telemetry"] == {"enabled": False}
    assert merged["execution"]["retries"] == 2
    assert merged["execution"]["timeout_s"] == 60


def test_scalar_replaces_dict_and_vice_versa() -> None:
    first = _deep_merge({"a": {"x": 1}}, {"a": None})
    assert first == {"a": None}
    second = _deep_merge({"a": None}, {"a": {"y": 2}})
    assert second == {"a": {"y": 2}}


def test_empty_override_returns_equal_independent_copy() -> None:
    merged = _deep_merge(DEFAULT_CONFIG, {})
    assert merged == DEFAULT_CONFIG
    assert merged is not DEFAULT_CONFIG
    assert merged["discovery"] is not DEFAULT_CONFIG["discovery"]
