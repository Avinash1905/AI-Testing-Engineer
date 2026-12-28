"""Unit tests for deterministic snapshot payload normalization."""

from __future__ import annotations

import importlib
import json
import re
from typing import Any

import pytest

_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\b")


def _normalize_value(value: Any, volatile_keys: frozenset[str] = frozenset()) -> Any:
    """Recursively scrub volatile keys, UUIDs, and ISO timestamps for stable snapshots."""
    if isinstance(value, dict):
        return {
            k: "<IGNORED>" if k in volatile_keys else _normalize_value(v, volatile_keys)
            for k, v in sorted(value.items())
        }
    if isinstance(value, list):
        return [_normalize_value(item, volatile_keys) for item in value]
    if isinstance(value, str):
        text = _UUID_RE.sub("<UUID>", value)
        return _ISO_TS_RE.sub("<TIMESTAMP>", text)
    return value


def _serialize_snapshot(payload: Any, volatile_keys: frozenset[str] = frozenset()) -> str:
    return json.dumps(_normalize_value(payload, volatile_keys), indent=2, sort_keys=True)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.snapshots")
    except ImportError:
        pytest.skip("aite.generation.snapshots not importable in standalone environment")
    assert mod is not None


def test_normalize_scrubs_uuid_and_iso_timestamps() -> None:
    payload = {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "created_at": "2026-01-15T08:30:45.123Z",
        "nested": [{"ref": "123e4567-e89b-12d3-a456-426614174000"}],
    }
    norm = _normalize_value(payload)
    assert norm["id"] == "<UUID>"
    assert norm["created_at"] == "<TIMESTAMP>"
    assert norm["nested"][0]["ref"] == "<UUID>"


def test_normalize_masks_volatile_keys() -> None:
    payload = {"duration_ms": 42, "status": "ok"}
    norm = _normalize_value(payload, volatile_keys=frozenset({"duration_ms"}))
    assert norm == {"duration_ms": "<IGNORED>", "status": "ok"}


def test_serialize_snapshot_is_key_order_independent() -> None:
    a = {"b": 2, "a": 1}
    b = {"a": 1, "b": 2}
    assert _serialize_snapshot(a) == _serialize_snapshot(b)


def test_normalize_is_idempotent() -> None:
    payload = {"id": "550e8400-e29b-41d4-a716-446655440000", "items": [1, "ok", True, None]}
    once = _normalize_value(payload)
    twice = _normalize_value(once)
    assert twice == once
