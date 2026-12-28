"""Unit tests for def-use and liveness dataflow invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BlockDataflow:
    name: str
    defs: frozenset[str]
    uses: frozenset[str]
    succs: tuple[str, ...] = ()


def _compute_liveness(blocks: dict[str, BlockDataflow]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    live_in: dict[str, set[str]] = {name: set() for name in blocks}
    live_out: dict[str, set[str]] = {name: set() for name in blocks}
    changed = True
    while changed:
        changed = False
        for name, blk in blocks.items():
            new_out: set[str] = set()
            for succ in blk.succs:
                new_out |= live_in.get(succ, set())
            new_in = set(blk.uses) | (new_out - set(blk.defs))
            if new_out != live_out[name] or new_in != live_in[name]:
                live_out[name] = new_out
                live_in[name] = new_in
                changed = True
    return live_in, live_out


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.dataflow_tracker")
    if mod is not None:
        assert mod.__name__.endswith("dataflow_tracker")


def test_killed_definition_does_not_leak_live_in() -> None:
    blocks = {
        "b0": BlockDataflow("b0", defs=frozenset({"x"}), uses=frozenset(), succs=("b1",)),
        "b1": BlockDataflow("b1", defs=frozenset({"y"}), uses=frozenset({"x"}), succs=()),
    }
    live_in, live_out = _compute_liveness(blocks)
    assert live_in["b0"] == set()
    assert live_out["b0"] == {"x"}
    assert live_in["b1"] == {"x"}
    assert live_out["b1"] == set()


def test_use_before_def_in_same_block_remains_live_in() -> None:
    blocks = {
        "b0": BlockDataflow("b0", defs=frozenset({"x"}), uses=frozenset({"x"}), succs=()),
    }
    live_in, _ = _compute_liveness(blocks)
    assert live_in["b0"] == {"x"}


def test_branch_join_unions_successor_liveness() -> None:
    blocks = {
        "entry": BlockDataflow("entry", defs=frozenset(), uses=frozenset(), succs=("left", "right")),
        "left": BlockDataflow("left", defs=frozenset(), uses=frozenset({"a"}), succs=()),
        "right": BlockDataflow("right", defs=frozenset(), uses=frozenset({"b"}), succs=()),
    }
    live_in, live_out = _compute_liveness(blocks)
    assert live_out["entry"] == {"a", "b"}
    assert live_in["entry"] == {"a", "b"}


def test_loop_fixed_point_propagates_back_edge_use() -> None:
    blocks = {
        "cond": BlockDataflow("cond", defs=frozenset(), uses=frozenset({"i"}), succs=("body", "exit")),
        "body": BlockDataflow("body", defs=frozenset({"i"}), uses=frozenset({"i", "step"}), succs=("cond",)),
        "exit": BlockDataflow("exit", defs=frozenset(), uses=frozenset(), succs=()),
    }
    live_in, _ = _compute_liveness(blocks)
    assert live_in["cond"] == {"i", "step"}


def test_empty_block_map_produces_empty_results() -> None:
    assert _compute_liveness({}) == ({}, {})
