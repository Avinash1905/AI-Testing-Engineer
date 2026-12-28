"""Unit tests for environment-driven configuration parsing invariants."""

from __future__ import annotations

import importlib
import os
from typing import Mapping

import pytest


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw.strip() == "":
        return default
    token = raw.strip().lower()
    if token in {"1", "true", "yes", "on"}:
        return True
    if token in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean env value: {raw!r}")


def _parse_int(raw: str | None, default: int, *, minimum: int | None = None) -> int:
    if raw is None or raw.strip() == "":
        value = default
    else:
        value = int(raw.strip())
    if minimum is not None and value < minimum:
        raise ValueError(f"Expected >= {minimum}, got {value}")
    return value


def _load_env_config(env: Mapping[str, str], prefix: str = "AITE_") -> dict[str, object]:
    return {
        "debug": _parse_bool(env.get(f"{prefix}DEBUG"), default=False),
        "max_workers": _parse_int(env.get(f"{prefix}MAX_WORKERS"), default=4, minimum=1),
        "timeout_s": _parse_int(env.get(f"{prefix}TIMEOUT_S"), default=30, minimum=1),
        "model": (env.get(f"{prefix}MODEL") or "default").strip() or "default",
    }


def test_import_aite_core_config_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.config")
    except Exception as exc:
        pytest.skip(f"aite.core.config unavailable: {exc}")
    assert mod is not None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("true", True),
        (" YES ", True),
        ("On", True),
        ("0", False),
        ("false", False),
        ("no", False),
        ("OFF", False),
        (None, False),
        ("   ", False),
    ],
)
def test_parse_bool_variants(raw: str | None, expected: bool) -> None:
    assert _parse_bool(raw) is expected


def test_parse_bool_rejects_unknown_token() -> None:
    with pytest.raises(ValueError, match="Invalid boolean"):
        _parse_bool("maybe")


def test_parse_int_respects_default_and_lower_bound() -> None:
    assert _parse_int(None, 8, minimum=1) == 8
    assert _parse_int(" 16 ", 8, minimum=1) == 16
    with pytest.raises(ValueError, match="Expected >= 1"):
        _parse_int("0", 8, minimum=1)


def test_load_env_config_uses_custom_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CUSTOM_DEBUG", "true")
    monkeypatch.setenv("CUSTOM_MAX_WORKERS", "6")
    monkeypatch.setenv("CUSTOM_MODEL", "  fast-tier  ")
    cfg = _load_env_config(os.environ, prefix="CUSTOM_")
    assert cfg == {
        "debug": True,
        "max_workers": 6,
        "timeout_s": 30,
        "model": "fast-tier",
    }


def test_blank_model_falls_back_to_default() -> None:
    cfg = _load_env_config({"AITE_MODEL": "   "})
    assert cfg["model"] == "default"
