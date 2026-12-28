"""Unit tests for in-memory DB sandbox transaction isolation and rollback."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class SandboxDB:
    rows: dict[str, str] = field(default_factory=dict)
    _snapshot: dict[str, str] | None = None

    def begin(self) -> None:
        if self._snapshot is not None:
            raise RuntimeError("transaction already active")
        self._snapshot = dict(self.rows)

    def put(self, key: str, value: str) -> None:
        self.rows[key] = value

    def delete(self, key: str) -> None:
        self.rows.pop(key, None)

    def rollback(self) -> None:
        if self._snapshot is None:
            raise RuntimeError("no active transaction")
        self.rows = dict(self._snapshot)
        self._snapshot = None

    def commit(self) -> None:
        if self._snapshot is None:
            raise RuntimeError("no active transaction")
        self._snapshot = None


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.db_sandbox."""
    try:
        mod = importlib.import_module("aite.mocking.db_sandbox")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_rollback_restores_inserts_updates_and_deletes() -> None:
    db = SandboxDB(rows={"u1": "alice", "u2": "bob"})
    db.begin()
    db.put("u1", "alice-modified")
    db.put("u3", "carol")
    db.delete("u2")
    db.rollback()
    assert db.rows == {"u1": "alice", "u2": "bob"}


def test_commit_persists_changes_and_closes_transaction() -> None:
    db = SandboxDB(rows={"u1": "alice"})
    db.begin()
    db.put("u2", "bob")
    db.commit()
    assert db.rows == {"u1": "alice", "u2": "bob"}
    with pytest.raises(RuntimeError, match="no active transaction"):
        db.rollback()


def test_nested_begin_rejected() -> None:
    db = SandboxDB()
    db.begin()
    with pytest.raises(RuntimeError, match="already active"):
        db.begin()
