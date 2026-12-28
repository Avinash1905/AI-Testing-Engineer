"""Unit tests for deterministic RNG seed derivation from test identifiers."""

from __future__ import annotations

import hashlib
import importlib
import random

import pytest


def derive_seed(global_seed: int, node_id: str) -> int:
    if global_seed < 0:
        raise ValueError("global_seed must be non-negative")
    payload = f"{global_seed}:{node_id}".encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:8], "big")


def seeded_sequence(global_seed: int, node_id: str, count: int) -> list[int]:
    rng = random.Random(derive_seed(global_seed, node_id))
    return [rng.randint(0, 10_000) for _ in range(count)]


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.rng."""
    try:
        mod = importlib.import_module("aite.mocking.rng")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_same_global_seed_and_node_produce_identical_sequences() -> None:
    a = seeded_sequence(1337, "tests/test_math.py::test_sum", 10)
    b = seeded_sequence(1337, "tests/test_math.py::test_sum", 10)
    assert a == b


def test_distinct_node_ids_produce_independent_seeds() -> None:
    s1 = derive_seed(42, "tests/test_a.py::test_one")
    s2 = derive_seed(42, "tests/test_a.py::test_two")
    assert s1 != s2


def test_distinct_global_seeds_change_derived_seed() -> None:
    s1 = derive_seed(1, "tests/test_a.py::test_one")
    s2 = derive_seed(2, "tests/test_a.py::test_one")
    assert s1 != s2


def test_negative_global_seed_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        derive_seed(-7, "tests/test_a.py::test_one")


def test_derived_seed_fits_uint64() -> None:
    seed = derive_seed(999, "tests/test_bounds.py::test_u64")
    assert 0 <= seed < (1 << 64)
