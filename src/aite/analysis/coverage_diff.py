"""Branch and unified-diff coverage gate evaluation."""

from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import re
from typing import Sequence

from aite.analysis.coverage_parser import CoverageReport, normalize_coverage_path

_DIFF_FILE_RE = re.compile(r"^\+\+\+\s+(?:b/)?(.+)$")
_HUNK_HEADER_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True, slots=True)
class CoveragePolicy:
    """Minimum coverage thresholds and exclusion globs enforced by the gate."""

    min_diff_line_rate: float = 0.80
    min_diff_branch_rate: float = 0.70
    min_total_line_rate: float = 0.70
    min_total_branch_rate: float = 0.60
    max_regression: float = 0.02
    exclude_patterns: tuple[str, ...] = ("tests/*", "*/tests/*", "*__init__.py")


@dataclass(frozen=True, slots=True)
class FileDiffCoverage:
    """Coverage breakdown for added/modified lines in a single file."""

    path: str
    changed_lines: tuple[int, ...]
    instrumented_lines: tuple[int, ...]
    covered_lines: tuple[int, ...]
    uncovered_lines: tuple[int, ...]
    branches_covered: int
    branches_total: int

    @property
    def line_rate(self) -> float:
        return (
            len(self.covered_lines) / len(self.instrumented_lines)
            if self.instrumented_lines
            else 1.0
        )

    @property
    def branch_rate(self) -> float:
        return (
            self.branches_covered / self.branches_total
            if self.branches_total > 0
            else 1.0
        )


@dataclass(frozen=True, slots=True)
class GateResult:
    """Result of evaluating a CoverageReport against a diff and policy."""

    passed: bool
    diff_line_rate: float
    diff_branch_rate: float
    total_line_rate: float
    total_branch_rate: float
    files: tuple[FileDiffCoverage, ...]
    violations: tuple[str, ...]

    def format_summary(self) -> str:
        """Render a concise Markdown summary suitable for PR comments."""
        status = "PASSED" if self.passed else "FAILED"
        lines = [
            f"Coverage Gate: **{status}**",
            f"- Diff line coverage: {self.diff_line_rate * 100:.1f}%",
            f"- Diff branch coverage: {self.diff_branch_rate * 100:.1f}%",
            f"- Total line coverage: {self.total_line_rate * 100:.1f}%",
            f"- Total branch coverage: {self.total_branch_rate * 100:.1f}%",
        ]
        if self.violations:
            lines.append("Violations:")
            lines.extend(f"- {violation}" for violation in self.violations)
        return "\n".join(lines)


def parse_unified_diff_lines(diff_text: str) -> dict[str, set[int]]:
    """Extract added or modified line numbers per destination file from a unified diff."""
    changed: dict[str, set[int]] = {}
    current_file: str | None = None
    new_lineno = 0
    in_hunk = False

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current_file = None
            in_hunk = False
            continue
        file_match = _DIFF_FILE_RE.match(line)
        if file_match:
            target = file_match.group(1).strip()
            if target == "/dev/null":
                current_file = None
            else:
                current_file = normalize_coverage_path(target)
                changed.setdefault(current_file, set())
            in_hunk = False
            continue
        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match and current_file is not None:
            new_lineno = int(hunk_match.group(1))
            in_hunk = True
            continue
        if not in_hunk or current_file is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            changed[current_file].add(new_lineno)
            new_lineno += 1
        elif line.startswith("-") and not line.startswith("---"):
            continue
        elif line.startswith(" "):
            new_lineno += 1

    return {path: lines for path, lines in changed.items() if lines}


class CoverageDiffGate:
    """Evaluates total, diff, branch, and baseline regression coverage gates."""

    def __init__(self, policy: CoveragePolicy | None = None) -> None:
        self.policy = policy or CoveragePolicy()

    def evaluate(
        self,
        report: CoverageReport,
        diff_lines: dict[str, set[int]] | str,
        baseline: CoverageReport | None = None,
    ) -> GateResult:
        """Evaluate coverage against changed lines and optional baseline report."""
        parsed_diff = (
            parse_unified_diff_lines(diff_lines)
            if isinstance(diff_lines, str)
            else {normalize_coverage_path(k): set(v) for k, v in diff_lines.items()}
        )

        file_results: list[FileDiffCoverage] = []
        diff_inst = 0
        diff_cov = 0
        diff_br_total = 0
        diff_br_cov = 0

        for path in sorted(parsed_diff):
            if self._is_excluded(path, self.policy.exclude_patterns):
                continue
            target_lines = sorted(parsed_diff[path])
            file_cov = report.get_file(path)
            if file_cov is None:
                continue
            instrumented = [ln for ln in target_lines if ln in file_cov.lines]
            covered = [ln for ln in instrumented if file_cov.lines[ln] > 0]
            uncovered = [ln for ln in instrumented if file_cov.lines[ln] <= 0]
            br_covered = sum(
                file_cov.branches[ln].covered for ln in target_lines if ln in file_cov.branches
            )
            br_total = sum(
                file_cov.branches[ln].total for ln in target_lines if ln in file_cov.branches
            )
            file_results.append(
                FileDiffCoverage(
                    path=path,
                    changed_lines=tuple(target_lines),
                    instrumented_lines=tuple(instrumented),
                    covered_lines=tuple(covered),
                    uncovered_lines=tuple(uncovered),
                    branches_covered=br_covered,
                    branches_total=br_total,
                )
            )
            diff_inst += len(instrumented)
            diff_cov += len(covered)
            diff_br_total += br_total
            diff_br_cov += br_covered

        diff_line_rate = (diff_cov / diff_inst) if diff_inst > 0 else 1.0
        diff_branch_rate = (diff_br_cov / diff_br_total) if diff_br_total > 0 else 1.0
        total_line_rate = report.line_rate
        total_branch_rate = report.branch_rate

        violations: list[str] = []
        if diff_inst > 0 and diff_line_rate < self.policy.min_diff_line_rate:
            violations.append(
                f"Diff line coverage {diff_line_rate * 100:.1f}% < "
                f"required {self.policy.min_diff_line_rate * 100:.1f}%."
            )
        if diff_br_total > 0 and diff_branch_rate < self.policy.min_diff_branch_rate:
            violations.append(
                f"Diff branch coverage {diff_branch_rate * 100:.1f}% < "
                f"required {self.policy.min_diff_branch_rate * 100:.1f}%."
            )
        if report.lines_total > 0 and total_line_rate < self.policy.min_total_line_rate:
            violations.append(
                f"Total line coverage {total_line_rate * 100:.1f}% < "
                f"required {self.policy.min_total_line_rate * 100:.1f}%."
            )
        if report.branches_total > 0 and total_branch_rate < self.policy.min_total_branch_rate:
            violations.append(
                f"Total branch coverage {total_branch_rate * 100:.1f}% < "
                f"required {self.policy.min_total_branch_rate * 100:.1f}%."
            )
        if baseline is not None and baseline.lines_total > 0:
            drop = baseline.line_rate - total_line_rate
            if drop > self.policy.max_regression:
                violations.append(
                    f"Total line coverage regressed by {drop * 100:.1f}% "
                    f"(max allowed {self.policy.max_regression * 100:.1f}%)."
                )

        return GateResult(
            passed=not violations,
            diff_line_rate=round(diff_line_rate, 4),
            diff_branch_rate=round(diff_branch_rate, 4),
            total_line_rate=round(total_line_rate, 4),
            total_branch_rate=round(total_branch_rate, 4),
            files=tuple(file_results),
            violations=tuple(violations),
        )

    @staticmethod
    def _is_excluded(path: str, patterns: Sequence[str]) -> bool:
        return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)
