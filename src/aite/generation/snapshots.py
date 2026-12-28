"""Golden-file and structured snapshot manager with normalization and unified diffs."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Collection, Mapping, Pattern


@dataclass(frozen=True, slots=True)
class SnapshotConfig:
    """Behavior settings for snapshot serialization and matching."""

    update: bool = False
    sort_keys: bool = True
    indent: int = 2
    ignore_keys: frozenset[str] = frozenset()
    mask_patterns: tuple[tuple[str, str], ...] = ()
    extension: str = ".snap.json"


@dataclass(frozen=True, slots=True)
class SnapshotComparison:
    """Result of comparing an actual value against its stored golden snapshot."""

    name: str
    path: Path
    matched: bool
    status: str  # "matched" | "created" | "updated" | "mismatch" | "missing"
    diff: str = ""
    expected_hash: str = ""
    actual_hash: str = ""


class SnapshotManager:
    """Manages golden-file snapshots with canonical serialization and stale tracking."""

    def __init__(self, root_dir: str | Path, config: SnapshotConfig | None = None) -> None:
        self.root_dir = Path(root_dir)
        self.config = config or SnapshotConfig()
        self._compiled_masks: tuple[tuple[Pattern[str], str], ...] = tuple(
            (re.compile(pattern), repl) for pattern, repl in self.config.mask_patterns
        )
        self._seen: set[Path] = set()

    def snapshot_path(self, name: str) -> Path:
        """Compute a safe golden-file path for a snapshot name."""
        safe = re.sub(r"[^a-zA-Z0-9_./-]+", "_", name).strip("/").replace("..", "_")
        if not safe:
            raise ValueError("Snapshot name must not be empty")
        return self.root_dir / f"{safe}{self.config.extension}"

    def serialize(self, value: Any) -> str:
        """Normalize and serialize a value into deterministic canonical text."""
        normalized = self._normalize(value)
        text = json.dumps(normalized, sort_keys=self.config.sort_keys, indent=self.config.indent, default=str)
        for pattern, repl in self._compiled_masks:
            text = pattern.sub(repl, text)
        return text + "\n"

    def assert_match(self, name: str, actual: Any, *, update: bool | None = None) -> SnapshotComparison:
        """Compare ``actual`` against snapshot ``name``, creating or updating if enabled."""
        should_update = self.config.update if update is None else update
        path = self.snapshot_path(name)
        self._seen.add(path.resolve())
        actual_text = self.serialize(actual)
        actual_hash = self._sha256(actual_text)

        if not path.exists():
            if should_update:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(actual_text, encoding="utf-8")
                return SnapshotComparison(
                    name=name,
                    path=path,
                    matched=True,
                    status="created",
                    expected_hash=actual_hash,
                    actual_hash=actual_hash,
                )
            return SnapshotComparison(
                name=name,
                path=path,
                matched=False,
                status="missing",
                diff=f"Snapshot '{name}' does not exist at {path}",
                actual_hash=actual_hash,
            )

        expected_text = path.read_text(encoding="utf-8")
        expected_hash = self._sha256(expected_text)
        if expected_text == actual_text:
            return SnapshotComparison(
                name=name,
                path=path,
                matched=True,
                status="matched",
                expected_hash=expected_hash,
                actual_hash=actual_hash,
            )

        diff = self._unified_diff(expected_text, actual_text, name)
        if should_update:
            path.write_text(actual_text, encoding="utf-8")
            return SnapshotComparison(
                name=name,
                path=path,
                matched=True,
                status="updated",
                diff=diff,
                expected_hash=expected_hash,
                actual_hash=actual_hash,
            )

        return SnapshotComparison(
            name=name,
            path=path,
            matched=False,
            status="mismatch",
            diff=diff,
            expected_hash=expected_hash,
            actual_hash=actual_hash,
        )

    def find_stale(self) -> list[Path]:
        """Return snapshot files on disk that were not referenced in this session."""
        if not self.root_dir.exists():
            return []
        stale: list[Path] = []
        suffix = self.config.extension
        for candidate in sorted(self.root_dir.rglob(f"*{suffix}")):
            if candidate.resolve() not in self._seen:
                stale.append(candidate)
        return stale

    def prune_stale(self) -> list[Path]:
        """Delete stale snapshot files and return the removed paths."""
        removed = self.find_stale()
        for path in removed:
            path.unlink()
        return removed

    def reset_session(self) -> None:
        """Clear the tracked snapshot set for a new test run."""
        self._seen.clear()

    def _normalize(self, value: Any) -> Any:
        if isinstance(value, Mapping):
            return {
                str(k): ("<IGNORED>" if str(k) in self.config.ignore_keys else self._normalize(v))
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._normalize(item) for item in value]
        if isinstance(value, set):
            return sorted((self._normalize(item) for item in value), key=repr)
        return value

    @staticmethod
    def _unified_diff(expected: str, actual: str, name: str) -> str:
        lines = difflib.unified_diff(
            expected.splitlines(keepends=True),
            actual.splitlines(keepends=True),
            fromfile=f"{name} (expected)",
            tofile=f"{name} (actual)",
        )
        return "".join(lines)

    @staticmethod
    def _sha256(content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
