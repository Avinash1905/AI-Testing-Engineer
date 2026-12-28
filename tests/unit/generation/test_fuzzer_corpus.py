"""Unit tests for coverage-guided fuzzer corpus deduplication and mutation."""

from __future__ import annotations

import hashlib
import importlib
import random
from dataclasses import dataclass, field

import pytest


@dataclass
class Corpus:
    seeds: dict[str, bytes] = field(default_factory=dict)
    covered_edges: set[str] = field(default_factory=set)

    def add_if_interesting(self, payload: bytes, edges: set[str]) -> bool:
        """Retain payload only if it discovers at least one previously unseen edge."""
        new_edges = edges - self.covered_edges
        if not new_edges:
            return False
        digest = hashlib.sha256(payload).hexdigest()[:16]
        self.seeds[digest] = payload
        self.covered_edges.update(new_edges)
        return True


def _mutate_bitflip(data: bytes, rng: random.Random) -> bytes:
    """Flip a single bit in data, returning a new immutable bytes object."""
    if not data:
        return b"\x01"
    buf = bytearray(data)
    idx = rng.randrange(len(buf))
    bit = 1 << rng.randrange(8)
    buf[idx] ^= bit
    return bytes(buf)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.fuzzer")
    except ImportError:
        pytest.skip("aite.generation.fuzzer not importable in standalone environment")
    assert mod is not None


def test_corpus_accepts_new_coverage_and_rejects_redundant_edges() -> None:
    corpus = Corpus()
    assert corpus.add_if_interesting(b"abc", {"e1", "e2"}) is True
    assert corpus.add_if_interesting(b"xyz", {"e1"}) is False
    assert corpus.add_if_interesting(b"xyz", {"e2", "e3"}) is True
    assert len(corpus.seeds) == 2
    assert corpus.covered_edges == {"e1", "e2", "e3"}


def test_corpus_ignores_empty_edge_set() -> None:
    corpus = Corpus()
    assert corpus.add_if_interesting(b"noop", set()) is False
    assert corpus.seeds == {}


def test_mutate_bitflip_preserves_length_and_flips_exactly_one_bit() -> None:
    original = b"hello_fuzzer"
    mutated = _mutate_bitflip(original, random.Random(11))
    assert len(mutated) == len(original)
    diff_bits = sum((a ^ b).bit_count() for a, b in zip(original, mutated))
    assert diff_bits == 1


def test_mutate_bitflip_handles_empty_seed() -> None:
    assert _mutate_bitflip(b"", random.Random(0)) == b"\x01"


def test_mutate_bitflip_is_deterministic_per_seed() -> None:
    payload = b"\x00\xff\xaa\x55"
    assert _mutate_bitflip(payload, random.Random(99)) == _mutate_bitflip(payload, random.Random(99))
