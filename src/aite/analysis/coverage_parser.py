"""Parsers for Cobertura XML and LCOV coverage reports."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import xml.etree.ElementTree as ET

_COBERTURA_COND_RE = re.compile(r"\((\d+)/(\d+)\)")


@dataclass(frozen=True, slots=True)
class BranchCoverage:
    """Line-level branch coverage counts."""

    covered: int
    total: int

    @property
    def rate(self) -> float:
        return (self.covered / self.total) if self.total > 0 else 1.0


@dataclass(slots=True)
class FileCoverage:
    """Normalized line and branch coverage data for a single source file."""

    path: str
    lines: dict[int, int] = field(default_factory=dict)
    branches: dict[int, BranchCoverage] = field(default_factory=dict)

    @property
    def lines_total(self) -> int:
        return len(self.lines)

    @property
    def lines_covered(self) -> int:
        return sum(1 for hits in self.lines.values() if hits > 0)

    @property
    def line_rate(self) -> float:
        return (self.lines_covered / self.lines_total) if self.lines_total > 0 else 1.0

    @property
    def branches_total(self) -> int:
        return sum(branch.total for branch in self.branches.values())

    @property
    def branches_covered(self) -> int:
        return sum(branch.covered for branch in self.branches.values())

    @property
    def branch_rate(self) -> float:
        return (
            self.branches_covered / self.branches_total if self.branches_total > 0 else 1.0
        )

    @property
    def uncovered_lines(self) -> tuple[int, ...]:
        return tuple(sorted(lineno for lineno, hits in self.lines.items() if hits <= 0))

    def merge(self, other: FileCoverage) -> None:
        """Merge another FileCoverage record for the same file path."""
        for lineno, hits in other.lines.items():
            self.lines[lineno] = self.lines.get(lineno, 0) + hits
        for lineno, branch in other.branches.items():
            existing = self.branches.get(lineno)
            if existing is None:
                self.branches[lineno] = branch
            else:
                self.branches[lineno] = BranchCoverage(
                    covered=max(existing.covered, branch.covered),
                    total=max(existing.total, branch.total),
                )


@dataclass(slots=True)
class CoverageReport:
    """Aggregated coverage data across all reported files."""

    format_name: str
    files: dict[str, FileCoverage] = field(default_factory=dict)

    @property
    def lines_total(self) -> int:
        return sum(fc.lines_total for fc in self.files.values())

    @property
    def lines_covered(self) -> int:
        return sum(fc.lines_covered for fc in self.files.values())

    @property
    def line_rate(self) -> float:
        return (self.lines_covered / self.lines_total) if self.lines_total > 0 else 1.0

    @property
    def branches_total(self) -> int:
        return sum(fc.branches_total for fc in self.files.values())

    @property
    def branches_covered(self) -> int:
        return sum(fc.branches_covered for fc in self.files.values())

    @property
    def branch_rate(self) -> float:
        return (
            self.branches_covered / self.branches_total if self.branches_total > 0 else 1.0
        )

    def add_file(self, coverage: FileCoverage) -> None:
        """Insert or merge a normalized file coverage entry."""
        key = normalize_coverage_path(coverage.path)
        coverage.path = key
        existing = self.files.get(key)
        if existing is None:
            self.files[key] = coverage
        else:
            existing.merge(coverage)

    def get_file(self, path: str) -> FileCoverage | None:
        """Look up coverage by exact normalized path or unique suffix match."""
        norm = normalize_coverage_path(path)
        if norm in self.files:
            return self.files[norm]
        for key, fc in self.files.items():
            if key.endswith("/" + norm) or norm.endswith("/" + key):
                return fc
        return None


def normalize_coverage_path(path: str) -> str:
    """Normalize Windows/POSIX separators and remove leading dot-slash."""
    norm = path.replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def parse_cobertura_xml(xml_text: str) -> CoverageReport:
    """Parse a Cobertura XML report string into a CoverageReport."""
    root = ET.fromstring(xml_text)
    report = CoverageReport(format_name="cobertura")
    for class_elem in root.iter("class"):
        filename = class_elem.attrib.get("filename")
        if not filename:
            continue
        file_cov = FileCoverage(path=normalize_coverage_path(filename))
        lines_container = class_elem.find("lines")
        if lines_container is None:
            continue
        for line_elem in lines_container.findall("line"):
            num_raw = line_elem.attrib.get("number")
            hits_raw = line_elem.attrib.get("hits", "0")
            if num_raw is None:
                continue
            lineno = int(num_raw)
            hits = int(float(hits_raw))
            file_cov.lines[lineno] = file_cov.lines.get(lineno, 0) + hits
            if line_elem.attrib.get("branch", "").lower() == "true":
                cond = line_elem.attrib.get("condition-coverage", "")
                match = _COBERTURA_COND_RE.search(cond)
                if match:
                    covered, total = int(match.group(1)), int(match.group(2))
                    file_cov.branches[lineno] = BranchCoverage(covered=covered, total=total)
        report.add_file(file_cov)
    return report


def parse_lcov(lcov_text: str) -> CoverageReport:
    """Parse an LCOV info tracefile string into a CoverageReport."""
    report = CoverageReport(format_name="lcov")
    current: FileCoverage | None = None
    branch_tally: dict[int, list[int]] = {}

    def _flush() -> None:
        nonlocal current, branch_tally
        if current is None:
            return
        for lineno, (covered, total) in branch_tally.items():
            current.branches[lineno] = BranchCoverage(covered=covered, total=total)
        report.add_file(current)
        current = None
        branch_tally = {}

    for raw_line in lcov_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("SF:"):
            _flush()
            current = FileCoverage(path=normalize_coverage_path(line[3:]))
        elif line == "end_of_record":
            _flush()
        elif current is None:
            continue
        elif line.startswith("DA:"):
            parts = line[3:].split(",")
            if len(parts) >= 2:
                lineno = int(parts[0])
                hits = int(parts[1])
                current.lines[lineno] = current.lines.get(lineno, 0) + hits
        elif line.startswith("BRDA:"):
            parts = line[5:].split(",")
            if len(parts) >= 4:
                lineno = int(parts[0])
                taken = parts[3] not in ("-", "0")
                counts = branch_tally.setdefault(lineno, [0, 0])
                counts[1] += 1
                if taken:
                    counts[0] += 1

    _flush()
    return report


def parse_coverage(content: str, format_hint: str | None = None) -> CoverageReport:
    """Parse coverage content using an explicit hint or content auto-detection."""
    hint = (format_hint or "").lower().strip()
    if hint == "cobertura":
        return parse_cobertura_xml(content)
    if hint == "lcov":
        return parse_lcov(content)
    stripped = content.lstrip()
    if stripped.startswith("<"):
        return parse_cobertura_xml(content)
    if "SF:" in content and ("DA:" in content or "end_of_record" in content):
        return parse_lcov(content)
    raise ValueError("Unable to detect coverage format; expected Cobertura XML or LCOV.")
