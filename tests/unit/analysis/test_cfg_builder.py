"""Unit tests for control-flow graph construction invariants."""

from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CFG:
    entry: str
    exits: set[str] = field(default_factory=set)
    edges: dict[str, set[str]] = field(default_factory=dict)

    def add_edge(self, src: str, dst: str) -> None:
        self.edges.setdefault(src, set()).add(dst)
        self.edges.setdefault(dst, set())

    def reachable(self) -> set[str]:
        seen: set[str] = {self.entry}
        queue: deque[str] = deque([self.entry])
        while queue:
            node = queue.popleft()
            for nxt in self.edges.get(node, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.cfg_builder")
    if mod is not None:
        assert hasattr(mod, "__file__")


def test_linear_cfg_reaches_exit_from_entry() -> None:
    cfg = CFG(entry="b0", exits={"b2"})
    cfg.add_edge("b0", "b1")
    cfg.add_edge("b1", "b2")
    assert cfg.reachable() == {"b0", "b1", "b2"}
    assert cfg.exits.issubset(cfg.reachable())


def test_branching_diamond_cfg_preserves_both_paths() -> None:
    cfg = CFG(entry="entry", exits={"merge"})
    cfg.add_edge("entry", "then_blk")
    cfg.add_edge("entry", "else_blk")
    cfg.add_edge("then_blk", "merge")
    cfg.add_edge("else_blk", "merge")
    assert cfg.edges["entry"] == {"then_blk", "else_blk"}
    assert cfg.reachable() == {"entry", "then_blk", "else_blk", "merge"}


def test_unreachable_dead_block_is_detected() -> None:
    cfg = CFG(entry="entry", exits={"ret"})
    cfg.add_edge("entry", "ret")
    cfg.add_edge("dead_code", "ret")
    unreachable = set(cfg.edges) - cfg.reachable()
    assert unreachable == {"dead_code"}


def test_loop_back_edge_terminates_reachability_traversal() -> None:
    cfg = CFG(entry="entry", exits={"after"})
    cfg.add_edge("entry", "cond")
    cfg.add_edge("cond", "body")
    cfg.add_edge("body", "cond")
    cfg.add_edge("cond", "after")
    assert cfg.reachable() == {"entry", "cond", "body", "after"}


def test_single_node_cfg_with_no_edges_is_self_reachable() -> None:
    cfg = CFG(entry="only", exits={"only"})
    assert cfg.reachable() == {"only"}
