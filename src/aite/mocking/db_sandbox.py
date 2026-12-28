"""Ephemeral SQLite database sandbox with savepoints, seeding, and snapshots."""

from __future__ import annotations

import re
import sqlite3
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_identifier(name: str) -> str:
    if not _IDENT_RE.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return name


@dataclass(frozen=True, slots=True)
class SandboxConfig:
    """Configuration options for :class:`DatabaseSandbox`."""

    in_memory: bool = True
    foreign_keys: bool = True
    journal_mode: str = "MEMORY"
    busy_timeout_ms: int = 5000


@dataclass(frozen=True, slots=True)
class TableSnapshot:
    """Row count and materialized contents of a single database table."""

    table: str
    columns: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]

    @property
    def row_count(self) -> int:
        return len(self.rows)


class DatabaseSandbox:
    """Manages an isolated SQLite database for deterministic integration tests."""

    def __init__(self, config: SandboxConfig | None = None) -> None:
        self._config = config or SandboxConfig()
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._db_path: str = ":memory:"
        self._conn: sqlite3.Connection | None = None
        self._savepoint_seq = 0

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("DatabaseSandbox is not open; call start() or use a with-block")
        return self._conn

    @property
    def db_path(self) -> str:
        return self._db_path

    def start(self) -> DatabaseSandbox:
        """Open the SQLite connection and configure sandbox pragmas."""
        if self._conn is not None:
            return self
        if not self._config.in_memory:
            self._temp_dir = tempfile.TemporaryDirectory(prefix="aite_db_")
            self._db_path = str(Path(self._temp_dir.name) / "sandbox.sqlite3")
        else:
            self._db_path = ":memory:"

        conn = sqlite3.connect(self._db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {int(self._config.busy_timeout_ms)}")
        conn.execute(f"PRAGMA foreign_keys = {'ON' if self._config.foreign_keys else 'OFF'}")
        if not self._config.in_memory:
            conn.execute(f"PRAGMA journal_mode = {self._config.journal_mode}")
        self._conn = conn
        return self

    def close(self) -> None:
        """Close the database connection and remove temporary files."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def __enter__(self) -> DatabaseSandbox:
        return self.start()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        """Execute a single SQL statement with optional positional parameters."""
        return self.connection.execute(sql, params)

    def execute_script(self, script: str) -> None:
        """Execute a multi-statement SQL script (e.g. schema DDL)."""
        self.connection.executescript(script)

    def apply_migrations(self, scripts: Sequence[str]) -> int:
        """Apply ordered SQL migration scripts and record them in ``_aite_migrations``."""
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS _aite_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        applied = 0
        for version, script in enumerate(scripts, start=1):
            row = self.execute(
                "SELECT 1 FROM _aite_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if row is not None:
                continue
            self.connection.executescript(script)
            self.execute("INSERT INTO _aite_migrations (version) VALUES (?)", (version,))
            applied += 1
        return applied

    def seed_rows(self, table: str, rows: Sequence[Mapping[str, Any]]) -> int:
        """Bulk-insert dictionary rows into ``table`` using parameterized SQL."""
        if not rows:
            return 0
        safe_table = _validate_identifier(table)
        columns = [_validate_identifier(col) for col in rows[0].keys()]
        placeholders = ", ".join("?" for _ in columns)
        col_sql = ", ".join(columns)
        sql = f"INSERT INTO {safe_table} ({col_sql}) VALUES ({placeholders})"
        values = [tuple(row.get(col) for col in columns) for row in rows]
        self.connection.executemany(sql, values)
        return len(values)

    def fetch_all(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        """Run a query and return rows as plain dictionaries."""
        cursor = self.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]

    def list_tables(self) -> tuple[str, ...]:
        """Return user table names sorted alphabetically."""
        rows = self.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
        return tuple(str(row["name"]) for row in rows)

    def snapshot_table(self, table: str) -> TableSnapshot:
        """Capture columns and all rows from ``table``."""
        safe_table = _validate_identifier(table)
        cursor = self.execute(f"SELECT * FROM {safe_table}")
        columns = tuple(desc[0] for desc in (cursor.description or ()))
        rows = tuple(dict(row) for row in cursor.fetchall())
        return TableSnapshot(table=safe_table, columns=columns, rows=rows)

    def snapshot_all(self) -> dict[str, TableSnapshot]:
        """Capture snapshots for every non-internal table."""
        return {name: self.snapshot_table(name) for name in self.list_tables()}

    def truncate_all(self, exclude: Sequence[str] = ("_aite_migrations",)) -> None:
        """Delete all rows from every user table while temporarily disabling FK checks."""
        excluded = set(exclude)
        self.execute("PRAGMA foreign_keys = OFF")
        try:
            for table in self.list_tables():
                if table not in excluded:
                    self.execute(f"DELETE FROM {_validate_identifier(table)}")
        finally:
            if self._config.foreign_keys:
                self.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def rollback_scope(self) -> Iterator[DatabaseSandbox]:
        """Wrap operations in a named savepoint that is always rolled back on exit."""
        self._savepoint_seq += 1
        sp_name = f"aite_sp_{self._savepoint_seq}"
        self.execute(f"SAVEPOINT {sp_name}")
        try:
            yield self
        finally:
            self.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            self.execute(f"RELEASE SAVEPOINT {sp_name}")
