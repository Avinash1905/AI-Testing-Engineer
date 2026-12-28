"""Surviving mutant analyzer, score calculator, and test-hardening recommender."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence

from .mutation_runner import MutantOutcome, MutantStatus, MutationRunReport


@dataclass(frozen=True, slots=True)
class SurvivorFinding:
    """Actionable diagnosis for a single surviving mutant."""

    mutant_id: str
    line: int
    kind: str
    description: str
    likely_equivalent: bool
    priority: int
    recommendation: str


@dataclass(frozen=True, slots=True)
class MutationScoreBreakdown:
    """Detailed mutation score metrics across operator categories."""

    total: int
    killed: int
    survived: int
    timeout: int
    error: int
    equivalent_suspects: int
    raw_score: float
    effective_score: float
    by_kind: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class SurvivorAnalysisReport:
    """Final analysis combining score breakdown, hotspots, and threshold gate."""

    breakdown: MutationScoreBreakdown
    findings: tuple[SurvivorFinding, ...]
    hotspot_lines: tuple[tuple[int, int], ...]
    meets_threshold: bool
    threshold: float


class SurvivorAnalyzer:
    """Analyzes surviving mutants to prioritize missing test assertions."""

    _RECOMMENDATIONS: dict[str, str] = {
        "arithmetic": "Add assertions checking exact numeric outputs on non-zero inputs.",
        "comparison": "Add boundary tests exactly at, just below, and just above the threshold.",
        "boolean_op": "Add truth-table tests where sub-conditions evaluate to mixed True/False values.",
        "constant": "Verify edge-case constants and assert literal output values directly.",
        "negate_if": "Cover both the taken and fall-through branches with distinct expected outputs.",
        "return_none": "Assert the concrete return value (not just absence of exceptions).",
    }

    _PRIORITY: dict[str, int] = {
        "return_none": 100,
        "negate_if": 90,
        "comparison": 85,
        "boolean_op": 80,
        "arithmetic": 75,
        "constant": 60,
    }

    def __init__(
        self,
        *,
        min_score: float = 0.80,
        equivalent_ids: Sequence[str] = (),
    ) -> None:
        if not 0.0 <= min_score <= 1.0:
            raise ValueError("min_score must be within [0.0, 1.0]")
        self.min_score = min_score
        self.equivalent_ids = frozenset(equivalent_ids)

    def analyze(self, report: MutationRunReport) -> SurvivorAnalysisReport:
        """Compute score breakdown and prioritized findings from a run report."""
        outcomes = report.outcomes
        findings: list[SurvivorFinding] = []
        line_counts: Counter[int] = Counter()

        killed = sum(1 for o in outcomes if o.status is MutantStatus.KILLED)
        timeout = sum(1 for o in outcomes if o.status is MutantStatus.TIMEOUT)
        error = sum(1 for o in outcomes if o.status is MutantStatus.ERROR)
        survivors = [o for o in outcomes if o.status is MutantStatus.SURVIVED]

        equiv_count = 0
        for outcome in survivors:
            likely_equiv = self._is_likely_equivalent(outcome)
            if likely_equiv:
                equiv_count += 1
            else:
                line_counts[outcome.line] += 1
            findings.append(
                SurvivorFinding(
                    mutant_id=outcome.mutant_id,
                    line=outcome.line,
                    kind=outcome.kind,
                    description=outcome.description,
                    likely_equivalent=likely_equiv,
                    priority=20 if likely_equiv else self._PRIORITY.get(outcome.kind, 50),
                    recommendation=(
                        "Inspect manually; mutant may be semantically equivalent."
                        if likely_equiv
                        else self._RECOMMENDATIONS.get(
                            outcome.kind, "Strengthen assertions covering this line."
                        )
                    ),
                )
            )

        findings.sort(key=lambda f: (-f.priority, f.line, f.mutant_id))

        raw_denom = killed + timeout + len(survivors)
        raw_score = (killed + timeout) / raw_denom if raw_denom else 0.0
        eff_denom = max(0, raw_denom - equiv_count)
        effective_score = (killed + timeout) / eff_denom if eff_denom else 1.0 if raw_denom else 0.0

        by_kind = self._score_by_kind(outcomes)
        breakdown = MutationScoreBreakdown(
            total=len(outcomes),
            killed=killed,
            survived=len(survivors),
            timeout=timeout,
            error=error,
            equivalent_suspects=equiv_count,
            raw_score=round(raw_score, 4),
            effective_score=round(effective_score, 4),
            by_kind=by_kind,
        )
        return SurvivorAnalysisReport(
            breakdown=breakdown,
            findings=tuple(findings),
            hotspot_lines=tuple(line_counts.most_common(10)),
            meets_threshold=effective_score >= self.min_score,
            threshold=self.min_score,
        )

    def redundant_tests(self, report: MutationRunReport) -> list[str]:
        """Return tests that kill a strict subset of mutants killed by another test."""
        sets = {name: frozenset(mids) for name, mids in report.kill_matrix.items()}
        redundant: list[str] = []
        for name, killed in sorted(sets.items()):
            if not killed:
                redundant.append(name)
                continue
            if any(other != name and killed < other_killed for other, other_killed in sets.items()):
                redundant.append(name)
        return redundant

    def _is_likely_equivalent(self, outcome: MutantOutcome) -> bool:
        if outcome.mutant_id in self.equivalent_ids:
            return True
        desc = outcome.description.lower()
        return "bump int 0" in desc and "unused" in desc

    @staticmethod
    def _score_by_kind(outcomes: Sequence[MutantOutcome]) -> dict[str, float]:
        totals: Counter[str] = Counter()
        killed: Counter[str] = Counter()
        for outcome in outcomes:
            if outcome.status in (MutantStatus.KILLED, MutantStatus.TIMEOUT, MutantStatus.SURVIVED):
                totals[outcome.kind] += 1
                if outcome.status in (MutantStatus.KILLED, MutantStatus.TIMEOUT):
                    killed[outcome.kind] += 1
        return {
            kind: round(killed[kind] / count, 4)
            for kind, count in sorted(totals.items())
            if count > 0
        }
