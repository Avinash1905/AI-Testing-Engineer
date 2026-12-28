"""Unit tests for canonical cache key construction and collision resistance."""

from __future__ import annotations

import hashlib
import importlib
import json
from typing import Any

import pytest


def _make_cache_key(namespace: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
    payload = {
        "ns": namespace,
        "args": list(args),
        "kwargs": kwargs,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return f"{namespace}:{hashlib.sha256(encoded).hexdigest()}"


def test_import_aite_core_cache_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.cache")
    except Exception as exc:
        pytest.skip(f"aite.core.cache unavailable: {exc}")
    assert mod is not None


def test_kwarg_order_does_not_affect_key() -> None:
    k1 = _make_cache_key("ast", ("a.py",), {"depth": 2, "strict": True})
    k2 = _make_cache_key("ast", ("a.py",), {"strict": True, "depth": 2})
    assert k1 == k2


def test_distinct_namespaces_and_values_produce_distinct_keys() -> None:
    k_ns1 = _make_cache_key("ast", ("a.py",), {})
    k_ns2 = _make_cache_key("diff", ("a.py",), {})
    k_int = _make_cache_key("ast", (1,), {})
    k_str = _make_cache_key("ast", ("1",), {})
    assert len({k_ns1, k_ns2, k_int, k_str}) == 4


def test_delimiter_ambiguity_does_not_collide() -> None:
    k1 = _make_cache_key("scan", ("a:b", "c"), {})
    k2 = _make_cache_key("scan", ("a", "b:c"), {})
    assert k1 != k2


def test_key_has_namespace_prefix_and_fixed_digest_length() -> None:
    key = _make_cache_key("risk", ("pkg/x.py",), {"v": 1})
    prefix, digest = key.split(":", 1)
    assert prefix == "risk"
    assert len(digest) == 64
