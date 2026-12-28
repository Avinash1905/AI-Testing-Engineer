"""Test-to-source file mapping and untested symbol gap detection."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aite.core.models import Severity
from aite.discovery.base import RepositoryIndex, SymbolKind, SymbolRecord

_TEST_PATH_PATTERNS = (
    re.compile(r"(^|/)tests?/"),
    re.compile(r"(^|/)__tests__/"),
    re.compile(r"(^|/)test_[^/]+\.py$"),
    re.compile(r"_test\.(py|go)$"),
    re.compile(r"\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$"),
    re.compile(r"(Test|Tests|IT)\.java$"),
)

_TEST_STEM_PREFIXES = ("test_",)
_TEST_STEM_SUFFIXES = ("_test", ".test", ".spec", "Test", "Tests", "IT")


def is_test_file(path: str | Path) -> bool:
    """Return True if ``path`` follows common test file naming conventions."""
    norm = str(path).replace("\\", "/")
    return any(pattern.search(norm) for pattern in _TEST_PATH_PATTERNS)


def _strip_test_affixes(stem: str) -> str:
    cleaned = stem
    for prefix in _TEST_STEM_PREFIXES:
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    for suffix in _TEST_STEM_SUFFIXES:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
    return cleaned.lower()


@dataclass(frozen=True, slots=True)
class TestMapping:
    """Links a production source file to candidate test files exercising it."""

    source_file: str
    test_files: tuple[str, ...]
    match_reasons: tuple[str, ...] = ()

    @property
    def is_covered(self) -> bool:
        return bool(self.test_files)


@dataclass(frozen=True, slots=True)
class CoverageGap:
    """An untested source file or public symbol discovered by :class:`GapFinder`."""

    file_path: str
    symbol: str | None
    kind: str
    severity: Severity
    reason: str
    complexity: int = 1
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "symbol": self.symbol,
            "kind": self.kind,
            "severity": self.severity.value,
            "reason": self.reason,
            "complexity": self.complexity,
            "line": self.line,
        }


@dataclass(frozen=True, slots=True)
class CoverageGapReport:
    """Summary of source-to-test mappings and identified coverage gaps."""

    total_source_files: int
    mapped_source_files: int
    total_public_symbols: int
    covered_public_symbols: int
    mappings: tuple[TestMapping, ...]
    gaps: tuple[CoverageGap, ...]
    orphan_tests: tuple[str, ...] = field(default_factory=tuple)

    @property
    def file_coverage_ratio(self) -> float:
        if self.total_source_files == 0:
            return 1.0
        return self.mapped_source_files / self.total_source_files

    @property
    def symbol_coverage_ratio(self) -> float:
        if self.total_public_symbols == 0:
            return 1.0
        return self.covered_public_symbols / self.total_public_symbols

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_source_files": self.total_source_files,
            "mapped_source_files": self.mapped_source_files,
            "file_coverage_ratio": round(self.file_coverage_ratio, 4),
            "total_public_symbols": self.total_public_symbols,
            "covered_public_symbols": self.covered_public_symbols,
            "symbol_coverage_ratio": round(self.symbol_coverage_ratio, 4),
            "gap_count": len(self.gaps),
            "orphan_tests": list(self.orphan_tests),
            "gaps": [gap.to_dict() for gap in self.gaps],
        }


class TestSourceMapper:
    """Infer relationships between test files and production source files."""

    def map_repository(self, repo_index: RepositoryIndex) -> tuple[list[TestMapping], list[str]]:
        source_files: list[str] = []
        test_files: list[str] = []

        for path in sorted(repo_index.files):
            if is_test_file(path):
                test_files.append(path)
            else:
                source_files.append(path)

        tests_by_stem: dict[str, list[str]] = defaultdict(list)
        test_imports: dict[str, set[str]] = {}
        for tpath in test_files:
            stem_key = _strip_test_affixes(Path(tpath).stem)
            tests_by_stem[stem_key].append(tpath)
            fidx = repo_index.files[tpath]
            refs: set[str] = set()
            for imp in fidx.imports:
                if imp.module:
                    refs.add(imp.module.lower())
                    refs.add(imp.module.split(".")[-1].split("/")[-1].lower())
                for name in imp.names:
                    refs.add(name.lower())
            test_imports[tpath] = refs

        used_tests: set[str] = set()
        mappings: list[TestMapping] = []
        for spath in source_files:
            src_stem = Path(spath).stem.lower()
            src_mod_parts = (
                spath.replace("\\", "/").removeprefix("src/").rsplit(".", 1)[0].lower()
            )
            src_dotted = src_mod_parts.replace("/", ".")

            matched: dict[str, list[str]] = defaultdict(list)
            for tpath in tests_by_stem.get(src_stem, ()):
                matched[tpath].append("filename")
            for tpath, refs in test_imports.items():
                if src_dotted in refs or (src_stem != "__init__" and src_stem in refs):
                    matched[tpath].append("import")

            for tpath in matched:
                used_tests.add(tpath)

            reasons = sorted({r for rlist in matched.values() for r in rlist})
            mappings.append(
                TestMapping(
                    source_file=spath,
                    test_files=tuple(sorted(matched)),
                    match_reasons=tuple(reasons),
                )
            )

        orphans = sorted(t for t in test_files if t not in used_tests)
        return mappings, orphans


class GapFinder:
    """Identify untested files and public symbols missing direct test references."""

    def __init__(self, mapper: TestSourceMapper | None = None) -> None:
        self._mapper = mapper or TestSourceMapper()

    def analyze(self, repo_index: RepositoryIndex) -> CoverageGapReport:
        mappings, orphans = self._mapper.map_repository(repo_index)
        gaps: list[CoverageGap] = []

        total_public = 0
        covered_public = 0
        mapped_files = 0

        for mapping in mappings:
            fidx = repo_index.files[mapping.source_file]
            public_syms = [
                s
                for s in fidx.symbols
                if s.is_public
                and s.kind in {SymbolKind.FUNCTION, SymbolKind.METHOD, SymbolKind.CLASS}
            ]
            total_public += len(public_syms)

            if not mapping.is_covered:
                max_c = max((s.complexity for s in public_syms), default=1)
                severity = (
                    Severity.CRITICAL
                    if max_c >= 12
                    else Severity.HIGH
                    if max_c >= 6 or len(public_syms) >= 5
                    else Severity.MEDIUM
                )
                gaps.append(
                    CoverageGap(
                        file_path=mapping.source_file,
                        symbol=None,
                        kind="file",
                        severity=severity,
                        reason=f"No test file mapped ({len(public_syms)} public symbols)",
                        complexity=max_c,
                        line=1,
                    )
                )
                continue

            mapped_files += 1
            referenced_names = self._collect_test_references(repo_index, mapping.test_files)
            for sym in public_syms:
                if self._is_symbol_referenced(sym, referenced_names):
                    covered_public += 1
                else:
                    severity = Severity.HIGH if sym.complexity >= 8 else Severity.LOW
                    gaps.append(
                        CoverageGap(
                            file_path=mapping.source_file,
                            symbol=sym.qualified_name,
                            kind=sym.kind.value,
                            severity=severity,
                            reason="Public symbol is not referenced by mapped tests",
                            complexity=sym.complexity,
                            line=sym.start_line,
                        )
                    )

        severity_order = {
            Severity.CRITICAL: 0,
            Severity.HIGH: 1,
            Severity.MEDIUM: 2,
            Severity.LOW: 3,
        }
        gaps.sort(key=lambda g: (severity_order[g.severity], -g.complexity, g.file_path))

        return CoverageGapReport(
            total_source_files=len(mappings),
            mapped_source_files=mapped_files,
            total_public_symbols=total_public,
            covered_public_symbols=covered_public,
            mappings=tuple(mappings),
            gaps=tuple(gaps),
            orphan_tests=tuple(orphans),
        )

    @staticmethod
    def _collect_test_references(
        repo_index: RepositoryIndex, test_files: tuple[str, ...]
    ) -> set[str]:
        refs: set[str] = set()
        for tpath in test_files:
            tidx = repo_index.files.get(tpath)
            if tidx is None:
                continue
            for imp in tidx.imports:
                for name in imp.names:
                    refs.add(name)
            for call in tidx.calls:
                refs.add(call.callee.split(".")[-1])
        return refs

    @staticmethod
    def _is_symbol_referenced(sym: SymbolRecord, refs: set[str]) -> bool:
        if sym.name in refs or sym.qualified_name in refs:
            return True
        if sym.parent and sym.parent.split(".")[-1] in refs:
            return True
        return False


__all__ = [
    "CoverageGap",
    "CoverageGapReport",
    "GapFinder",
    "TestMapping",
    "TestSourceMapper",
    "is_test_file",
]
