"""Flaky-history and hot-file test prioritization engine."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from aite.core.models import Severity
from aite.core.utils import clamp
from aite.discovery.coverage_gaps import CoverageGapReport
from aite.discovery.diff_scope import PRScope
from aite.discovery.risk_ranker import RiskAssessment


@dataclass(frozen=True, slots=True)
class FlakyHistoryRecord:
    """Historical flakiness statistics for a test target or source file."""

    target: str
    total_runs: int
    flaky_runs: int
    failed_runs: int = 0
    avg_duration_ms: float = 0.0

    def __post_init__(self) -> None:
        if self.total_runs < 0 or self.flaky_runs < 0 or self.failed_runs < 0:
            raise ValueError("Run counts must be non-negative")

    def smoothed_flake_rate(self, *, prior_alpha: float = 1.0, prior_beta: float = 9.0) -> float:
        """Beta-binomial smoothed flake rate preventing small-sample spikes."""
        return (self.flaky_runs + prior_alpha) / (self.total_runs + prior_alpha + prior_beta)

    def failure_rate(self) -> float:
        if self.total_runs <= 0:
            return 0.0
        return clamp((self.flaky_runs + self.failed_runs) / self.total_runs, 0.0, 1.0)


@dataclass(frozen=True, slots=True)
class HotFileRecord:
    """Recency-weighted repository churn and defect density for a source file."""

    file_path: str
    commits: int
    authors: int = 1
    bugfix_commits: int = 0
    days_since_last_change: float = 0.0

    def heat_score(self, *, half_life_days: float = 30.0) -> float:
        """Compute recency-decayed hotness score normalized to ``[0, 1)``."""
        if self.commits <= 0:
            return 0.0
        decay = math.exp(-math.log(2.0) * max(0.0, self.days_since_last_change) / half_life_days)
        raw = (self.commits + 2.0 * self.bugfix_commits + 0.5 * max(0, self.authors - 1)) * decay
        return clamp(raw / (raw + 6.0), 0.0, 1.0)


@dataclass(frozen=True, slots=True)
class PriorityWeights:
    """Weights controlling the composite prioritization formula."""

    risk: float = 0.30
    coverage_gap: float = 0.20
    flakiness: float = 0.20
    hot_file: float = 0.20
    diff_scope: float = 0.10

    def total(self) -> float:
        return self.risk + self.coverage_gap + self.flakiness + self.hot_file + self.diff_scope


@dataclass(frozen=True, slots=True)
class PriorityItem:
    """Ranked test or file target emitted by :class:`TestPrioritizer`."""

    rank: int
    target: str
    score: float
    severity: Severity
    components: Mapping[str, float] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "target": self.target,
            "score": round(self.score, 4),
            "severity": self.severity.value,
            "components": {k: round(v, 4) for k, v in self.components.items()},
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class PrioritizationReport:
    """Complete ordered prioritization plan with summary metadata."""

    items: tuple[PriorityItem, ...]
    total_candidates: int
    high_priority_count: int

    def top(self, n: int) -> list[PriorityItem]:
        return list(self.items[: max(0, n)])

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_candidates": self.total_candidates,
            "high_priority_count": self.high_priority_count,
            "items": [item.to_dict() for item in self.items],
        }


def _severity_for(score: float) -> Severity:
    if score >= 0.75:
        return Severity.CRITICAL
    if score >= 0.55:
        return Severity.HIGH
    if score >= 0.30:
        return Severity.MEDIUM
    return Severity.LOW


class TestPrioritizer:
    """Combine risk, gap, flake-history, hot-file, and PR-scope signals."""

    def __init__(
        self,
        weights: PriorityWeights | None = None,
        *,
        half_life_days: float = 30.0,
    ) -> None:
        self.weights = weights or PriorityWeights()
        self.half_life_days = half_life_days

    def prioritize(
        self,
        *,
        risk_assessments: Iterable[RiskAssessment] = (),
        gap_report: CoverageGapReport | None = None,
        flaky_history: Iterable[FlakyHistoryRecord] = (),
        hot_files: Iterable[HotFileRecord] = (),
        pr_scope: PRScope | None = None,
        limit: int | None = None,
    ) -> PrioritizationReport:
        risk_map = {item.file_path: item for item in risk_assessments}
        flake_map = {rec.target: rec for rec in flaky_history}
        hot_map = {rec.file_path: rec for rec in hot_files}
        gap_counts: dict[str, int] = {}
        unmapped_files: set[str] = set()

        if gap_report is not None:
            for mapping in gap_report.mappings:
                if not mapping.is_covered:
                    unmapped_files.add(mapping.source_file)
            for gap in gap_report.gaps:
                gap_counts[gap.file_path] = gap_counts.get(gap.file_path, 0) + 1

        changed_files = set(pr_scope.changed_files) if pr_scope is not None else set()
        candidates = (
            set(risk_map)
            | set(flake_map)
            | set(hot_map)
            | set(gap_counts)
            | unmapped_files
            | changed_files
        )

        w = self.weights
        denom = w.total() or 1.0
        scored: list[tuple[float, str, dict[str, float], tuple[str, ...]]] = []

        for target in sorted(candidates):
            risk_item = risk_map.get(target)
            risk_val = risk_item.score if risk_item is not None else 0.0

            if target in unmapped_files:
                gap_val = 1.0
            else:
                count = gap_counts.get(target, 0)
                gap_val = clamp(count / (count + 3.0), 0.0, 1.0) if count > 0 else 0.0

            flake_rec = flake_map.get(target)
            flake_val = flake_rec.smoothed_flake_rate() if flake_rec is not None else 0.0

            hot_rec = hot_map.get(target)
            hot_val = hot_rec.heat_score(half_life_days=self.half_life_days) if hot_rec else 0.0

            scope_val = 1.0 if target in changed_files else 0.0

            composite = clamp(
                (
                    risk_val * w.risk
                    + gap_val * w.coverage_gap
                    + flake_val * w.flakiness
                    + hot_val * w.hot_file
                    + scope_val * w.diff_scope
                )
                / denom,
                0.0,
                1.0,
            )

            reasons: list[str] = []
            if scope_val > 0:
                reasons.append("modified in active PR diff")
            if target in unmapped_files:
                reasons.append("no mapped test suite")
            elif gap_counts.get(target, 0) > 0:
                reasons.append(f"{gap_counts[target]} uncovered public symbol gap(s)")
            if flake_rec is not None and flake_rec.flaky_runs > 0:
                reasons.append(
                    f"flaky history ({flake_rec.flaky_runs}/{flake_rec.total_runs} runs)"
                )
            if hot_rec is not None and hot_val >= 0.45:
                reasons.append(
                    f"hot file ({hot_rec.commits} commits, {hot_rec.bugfix_commits} bugfixes)"
                )
            if risk_item is not None and risk_item.severity in {Severity.HIGH, Severity.CRITICAL}:
                reasons.append(f"{risk_item.severity.value} static risk ({risk_item.score:.2f})")

            components = {
                "risk": risk_val,
                "coverage_gap": gap_val,
                "flakiness": flake_val,
                "hot_file": hot_val,
                "diff_scope": scope_val,
            }
            scored.append((composite, target, components, tuple(reasons)))

        scored.sort(key=lambda row: (-row[0], row[1]))
        total_candidates = len(scored)
        if limit is not None:
            scored = scored[: max(0, limit)]

        items = tuple(
            PriorityItem(
                rank=idx,
                target=target,
                score=score,
                severity=_severity_for(score),
                components=components,
                reasons=reasons,
            )
            for idx, (score, target, components, reasons) in enumerate(scored, start=1)
        )
        high_count = sum(1 for item in items if item.severity in {Severity.HIGH, Severity.CRITICAL})
        return PrioritizationReport(
            items=items,
            total_candidates=total_candidates,
            high_priority_count=high_count,
        )


__all__ = [
    "FlakyHistoryRecord",
    "HotFileRecord",
    "PrioritizationReport",
    "PriorityItem",
    "PriorityWeights",
    "TestPrioritizer",
]
