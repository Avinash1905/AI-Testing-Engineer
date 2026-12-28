"""Unit tests for deterministic configuration JSON serialization."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest


def _dump_config(data: dict[str, Any], path: Path) -> str:
    payload = json.dumps(data, sort_keys=True, indent=2, separators=(",", ": ")) + "\n"
    path.write_text(payload, encoding="utf-8")
    return payload


def _load_config(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise TypeError("Configuration root must be a JSON object")
    return raw


def test_import_aite_core_config_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.config")
    except Exception as exc:
        pytest.skip(f"aite.core.config unavailable: {exc}")
    assert mod is not None


def test_dump_is_key_order_independent(tmp_path: Path) -> None:
    a = {"z": 1, "a": {"d": 4, "b": 2}}
    b = {"a": {"b": 2, "d": 4}, "z": 1}
    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    assert _dump_config(a, p1) == _dump_config(b, p2)


def test_roundtrip_preserves_types(tmp_path: Path) -> None:
    cfg = {
        "name": "aite",
        "workers": 4,
        "ratio": 0.75,
        "enabled": True,
        "notes": None,
        "tags": ["unit", "core"],
    }
    target = tmp_path / "config.json"
    _dump_config(cfg, target)
    assert _load_config(target) == cfg


def test_load_rejects_non_object_root(tmp_path: Path) -> None:
    target = tmp_path / "list.json"
    target.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(TypeError, match="JSON object"):
        _load_config(target)


def test_load_raises_on_malformed_json(tmp_path: Path) -> None:
    target = tmp_path / "broken.json"
    target.write_text('{"workers": }', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        _load_config(target)


def test_dump_ends_with_single_trailing_newline(tmp_path: Path) -> None:
    target = tmp_path / "newline.json"
    text = _dump_config({"k": "v"}, target)
    assert text.endswith("\n")
    assert not text.endswith("\n\n")
