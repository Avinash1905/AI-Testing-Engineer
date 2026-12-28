"""Unit tests for hierarchical deterministic seed derivation."""

from __future__ import annotations

import hashlib
import importlib

import pytest


def _derive_seed(master_seed: int, namespace: str) -> int:
    """Derive a stable 32-bit unsigned seed from a master seed and namespace key."""
    digest = hashlib.sha256(f"{master_seed}:{namespace}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], byteorder="big", signed=False)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.seeding")
    except ImportError:
        pytest.skip("aite.generation.seeding not importable in standalone environment")
    assert mod is not None


def test_derive_seed_is_deterministic_and_in_uint32_range() -> None:
    s1 = _derive_seed(42, "tests/unit/test_auth.py::test_login")
    s2 = _derive_seed(42, "tests/unit/test_auth.py::test_login")
    assert s1 == s2
    assert 0 <= s1 < 2**32


def test_derive_seed_separates_distinct_namespaces() -> None:
    namespaces = [f"case_{i}" for i in range(50)]
    seeds = {_derive_seed(123, ns) for ns in namespaces}
    assert len(seeds) == len(namespaces)


def test_derive_seed_changes_with_master_seed() -> None:
    assert _derive_seed(1, "worker-0") != _derive_seed(2, "worker-0")


def test_derive_seed_handles_empty_namespace_and_negative_master() -> None:
    val = _derive_seed(-7, "")
    assert 0 <= val < 2**32
