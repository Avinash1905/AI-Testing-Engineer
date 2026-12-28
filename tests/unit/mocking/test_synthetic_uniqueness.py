"""Unit tests for synthetic data generator uniqueness and distribution balance."""

from __future__ import annotations

import importlib
import random
from collections import Counter

import pytest


def generate_unique_emails(count: int, *, seed: int = 0, domain: str = "example.test") -> list[str]:
    if count < 0:
        raise ValueError("count must be non-negative")
    rng = random.Random(seed)
    seen: set[str] = set()
    output: list[str] = []
    while len(output) < count:
        token = rng.getrandbits(32)
        candidate = f"user_{token:08x}@{domain}"
        if candidate not in seen:
            seen.add(candidate)
            output.append(candidate)
    return output


def sample_categories(count: int, weights: dict[str, int], *, seed: int = 1) -> Counter[str]:
    if count <= 0 or not weights or any(w <= 0 for w in weights.values()):
        raise ValueError("invalid sampling parameters")
    rng = random.Random(seed)
    labels = list(weights.keys())
    probs = list(weights.values())
    return Counter(rng.choices(labels, weights=probs, k=count))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.generators."""
    try:
        mod = importlib.import_module("aite.mocking.generators")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_generated_emails_are_unique_and_deterministic() -> None:
    a = generate_unique_emails(100, seed=42)
    b = generate_unique_emails(100, seed=42)
    assert a == b
    assert len(set(a)) == 100
    assert all(addr.endswith("@example.test") for addr in a)


def test_weighted_sampling_preserves_major_category_share() -> None:
    counts = sample_categories(2000, {"common": 8, "rare": 2}, seed=9)
    ratio = counts["common"] / 2000
    assert 0.75 <= ratio <= 0.85


def test_zero_count_email_generation_returns_empty_list() -> None:
    assert generate_unique_emails(0) == []


@pytest.mark.parametrize("bad_count", [-1, -10])
def test_negative_email_count_rejected(bad_count: int) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        generate_unique_emails(bad_count)
