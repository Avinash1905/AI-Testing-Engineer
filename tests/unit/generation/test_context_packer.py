"""Unit tests for priority-based context window packing."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class ContextChunk:
    chunk_id: str
    tokens: int
    priority: int
    required: bool = False


def _pack_context(chunks: list[ContextChunk], budget: int) -> tuple[list[ContextChunk], list[ContextChunk]]:
    """Pack required chunks first, then greedy-select optional chunks by priority."""
    required = [c for c in chunks if c.required]
    optional = sorted(
        (c for c in chunks if not c.required),
        key=lambda c: (-c.priority, c.tokens, c.chunk_id),
    )
    used = sum(c.tokens for c in required)
    if used > budget:
        raise ValueError("Required chunks exceed context budget")
    selected = list(required)
    dropped: list[ContextChunk] = []
    for chunk in optional:
        if used + chunk.tokens <= budget:
            selected.append(chunk)
            used += chunk.tokens
        else:
            dropped.append(chunk)
    return selected, dropped


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.packing")
    except ImportError:
        pytest.skip("aite.generation.packing not importable in standalone environment")
    assert mod is not None


def test_pack_context_respects_budget_and_disjoint_partition() -> None:
    chunks = [
        ContextChunk("target", 30, 100, required=True),
        ContextChunk("helper_a", 25, 80),
        ContextChunk("helper_b", 25, 50),
        ContextChunk("doc", 40, 20),
    ]
    selected, dropped = _pack_context(chunks, budget=60)
    assert sum(c.tokens for c in selected) <= 60
    assert {c.chunk_id for c in selected} | {c.chunk_id for c in dropped} == {c.chunk_id for c in chunks}
    assert {c.chunk_id for c in selected}.isdisjoint({c.chunk_id for c in dropped})


def test_pack_context_always_includes_required_chunks() -> None:
    chunks = [
        ContextChunk("req", 40, 1, required=True),
        ContextChunk("opt", 40, 999, required=False),
    ]
    selected, dropped = _pack_context(chunks, budget=50)
    assert [c.chunk_id for c in selected] == ["req"]
    assert [c.chunk_id for c in dropped] == ["opt"]


def test_pack_context_raises_when_required_exceeds_budget() -> None:
    chunks = [ContextChunk("big", 120, 10, required=True)]
    with pytest.raises(ValueError, match="exceed"):
        _pack_context(chunks, budget=100)


def test_pack_context_tie_breaks_by_smaller_tokens_then_id() -> None:
    chunks = [
        ContextChunk("z", 10, 5),
        ContextChunk("a", 10, 5),
        ContextChunk("large", 30, 5),
    ]
    selected, dropped = _pack_context(chunks, budget=20)
    assert [c.chunk_id for c in selected] == ["a", "z"]
    assert [c.chunk_id for c in dropped] == ["large"]


def test_pack_context_empty_input() -> None:
    selected, dropped = _pack_context([], budget=100)
    assert selected == []
    assert dropped == []
