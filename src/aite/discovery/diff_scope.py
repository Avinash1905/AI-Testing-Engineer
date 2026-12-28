"""Unified diff parser and PR change-scope detector."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aite.core.utils import normalize_posix_path
from aite.discovery.base import RepositoryIndex, SymbolRecord
from aite.discovery.dep_map import DependencyMap, DependencyMapper

_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$")


@dataclass(frozen=True, slots=True)
class LineRange:
    """Inclusive 1-based line interval."""

    start: int
    end: int

    def overlaps(self, other_start: int, other_end: int) -> bool:
        return self.start <= other_end and other_start <= self.end


@dataclass(frozen=True, slots=True)
class HunkInfo:
    """Parsed unified diff hunk header and changed line numbers."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str = ""
    added_lines: tuple[int, ...] = ()
    removed_lines: tuple[int, ...] = ()

    @property
    def new_range(self) -> LineRange | None:
        if self.new_count <= 0:
            return None
        return LineRange(self.new_start, self.new_start + self.new_count - 1)


@dataclass(slots=True)
class FileDiff:
    """All hunks and status metadata for a single changed file in a diff."""

    path: str
    old_path: str | None = None
    is_new: bool = False
    is_deleted: bool = False
    is_renamed: bool = False
    hunks: list[HunkInfo] = field(default_factory=list)

    @property
    def added_line_numbers(self) -> set[int]:
        out: set[int] = set()
        for hunk in self.hunks:
            out.update(hunk.added_lines)
        return out

    @property
    def additions(self) -> int:
        return sum(len(h.added_lines) for h in self.hunks)

    @property
    def deletions(self) -> int:
        return sum(len(h.removed_lines) for h in self.hunks)

    def touched_ranges(self) -> list[LineRange]:
        ranges: list[LineRange] = []
        for hunk in self.hunks:
            if hunk.added_lines:
                ranges.append(LineRange(min(hunk.added_lines), max(hunk.added_lines)))
            elif hunk.new_range is not None:
                ranges.append(hunk.new_range)
        return ranges


@dataclass(frozen=True, slots=True)
class PRScope:
    """Resolved impact scope of a pull request or local diff."""

    changed_files: tuple[str, ...]
    changed_symbols: tuple[SymbolRecord, ...]
    impacted_modules: tuple[str, ...]
    total_additions: int
    total_deletions: int
    file_diffs: tuple[FileDiff, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "changed_files": list(self.changed_files),
            "changed_symbols": [sym.qualified_name for sym in self.changed_symbols],
            "impacted_modules": list(self.impacted_modules),
            "total_additions": self.total_additions,
            "total_deletions": self.total_deletions,
        }


def _strip_diff_prefix(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    return normalize_posix_path(cleaned)


def _path_to_module(path: str) -> str:
    clean = path.replace("\\", "/")
    if clean.startswith("src/"):
        clean = clean[4:]
    p = Path(clean)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else p.stem


class UnifiedDiffParser:
    """Parse standard unified git diffs into :class:`FileDiff` objects."""

    def parse(self, diff_text: str) -> list[FileDiff]:
        diffs: list[FileDiff] = []
        current: FileDiff | None = None
        lines = diff_text.splitlines()
        idx = 0

        while idx < len(lines):
            line = lines[idx]

            header_match = _DIFF_HEADER_RE.match(line)
            if header_match:
                if current is not None:
                    diffs.append(current)
                old_p = normalize_posix_path(header_match.group(1))
                new_p = normalize_posix_path(header_match.group(2))
                current = FileDiff(
                    path=new_p,
                    old_path=old_p if old_p != new_p else None,
                    is_renamed=old_p != new_p,
                )
                idx += 1
                continue

            if line.startswith("--- ") and current is None:
                old_raw = line[4:].strip()
                new_line = lines[idx + 1] if idx + 1 < len(lines) else ""
                if new_line.startswith("+++ "):
                    new_raw = new_line[4:].strip()
                    is_new = old_raw == "/dev/null"
                    is_deleted = new_raw == "/dev/null"
                    target = _strip_diff_prefix(old_raw if is_deleted else new_raw)
                    current = FileDiff(
                        path=target,
                        old_path=_strip_diff_prefix(old_raw) if not is_new else None,
                        is_new=is_new,
                        is_deleted=is_deleted,
                    )
                    idx += 2
                    continue

            if current is not None:
                if line.startswith("new file mode"):
                    current.is_new = True
                elif line.startswith("deleted file mode"):
                    current.is_deleted = True
                elif line.startswith("rename from "):
                    current.old_path = normalize_posix_path(line[12:])
                    current.is_renamed = True
                elif line.startswith("rename to "):
                    current.path = normalize_posix_path(line[10:])
                    current.is_renamed = True
                elif hunk_match := _HUNK_HEADER_RE.match(line):
                    old_start = int(hunk_match.group(1))
                    old_count = int(hunk_match.group(2) or "1")
                    new_start = int(hunk_match.group(3))
                    new_count = int(hunk_match.group(4) or "1")
                    hunk_header = hunk_match.group(5) or ""

                    old_line = old_start
                    new_line_num = new_start
                    added: list[int] = []
                    removed: list[int] = []
                    idx += 1
                    while idx < len(lines):
                        body_line = lines[idx]
                        if body_line.startswith(("diff --git ", "@@ ", "--- ")):
                            break
                        if body_line.startswith("+") and not body_line.startswith("+++"):
                            added.append(new_line_num)
                            new_line_num += 1
                        elif body_line.startswith("-") and not body_line.startswith("---"):
                            removed.append(old_line)
                            old_line += 1
                        elif body_line.startswith(" "):
                            old_line += 1
                            new_line_num += 1
                        idx += 1
                    current.hunks.append(
                        HunkInfo(
                            old_start=old_start,
                            old_count=old_count,
                            new_start=new_start,
                            new_count=new_count,
                            header=hunk_header,
                            added_lines=tuple(added),
                            removed_lines=tuple(removed),
                        )
                    )
                    continue
            idx += 1

        if current is not None:
            diffs.append(current)
        return diffs


class ScopeDetector:
    """Resolve which symbols and dependent modules are impacted by a diff."""

    def __init__(self, parser: UnifiedDiffParser | None = None) -> None:
        self._parser = parser or UnifiedDiffParser()

    def detect_from_diff(
        self,
        diff_text: str,
        repo_index: RepositoryIndex,
        *,
        dep_map: DependencyMap | None = None,
    ) -> PRScope:
        file_diffs = self._parser.parse(diff_text)
        active_dep_map = dep_map if dep_map is not None else DependencyMapper().build(repo_index)

        changed_files: list[str] = []
        changed_symbols: dict[str, SymbolRecord] = {}
        impacted_modules: set[str] = set()
        total_additions = 0
        total_deletions = 0

        for fdiff in file_diffs:
            changed_files.append(fdiff.path)
            total_additions += fdiff.additions
            total_deletions += fdiff.deletions

            mod = _path_to_module(fdiff.path)
            impacted_modules.add(mod)
            impacted_modules.update(active_dep_map.transitive_dependents(mod))

            file_index = repo_index.files.get(fdiff.path)
            if file_index is None:
                continue
            ranges = fdiff.touched_ranges()
            for sym in file_index.symbols:
                if any(r.overlaps(sym.start_line, sym.end_line) for r in ranges):
                    changed_symbols[sym.qualified_name] = sym

        return PRScope(
            changed_files=tuple(sorted(set(changed_files))),
            changed_symbols=tuple(
                sorted(changed_symbols.values(), key=lambda s: (s.file_path, s.start_line))
            ),
            impacted_modules=tuple(sorted(impacted_modules)),
            total_additions=total_additions,
            total_deletions=total_deletions,
            file_diffs=tuple(file_diffs),
        )


__all__ = [
    "FileDiff",
    "HunkInfo",
    "LineRange",
    "PRScope",
    "ScopeDetector",
    "UnifiedDiffParser",
]
