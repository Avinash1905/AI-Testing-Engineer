"""Complexity, coupling, and churn-based change-risk ranking engine."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from aite.core.models import Severity
from aite.core.utils import clamp
from aite.discovery.base import FileIndex, RepositoryIndex
from aite.discovery.dep_map import DependencyMap, DependencyMapper


@dataclass(frozen=True, slots=True)
class RiskWeights:
    """Normalized factor weights summing the composite risk score."""

    complexity: float = 0.30
    size: float = 0.15
    coupling: float = 0.25
    churn: float = 0.20
    coverage_gap: float = 0.10

    def total(self) -> float:
        return self.complexity + self.size + self.coupling + self.churn + self.coverage_gap


@dataclass(frozen=True, slots=True)
class FileRiskSignals:
    """Raw observable metrics feeding a file's risk computation."""

    file_path: str
    line_count: int
    symbol_count: int
    max_complexity: int
    avg_complexity: float
    fan_in: int = 0
    fan_out: int = 0
    churn_count: int = 0
    coverage_ratio: float | None = None


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    """Computed composite risk score, severity grade, and contributing factors."""

    file_path: str
    score: float
    severity: Severity
    signals: FileRiskSignals
    factors: Mapping[str, float] = field(default_factory=dict)
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "score": round(self.score, 4),
            "severity": self.severity.value,
            "factors": {k: round(v, 4) for k, v in self.factors.items()},
            "reasons": list(self.reasons),
            "signals": {
                "line_count": self.signals.line_count,
                "symbol_count": self.signals.symbol_count,
                "max_complexity": self.signals.max_complexity,
                "avg_complexity": round(self.signals.avg_complexity, 2),
                "fan_in": self.signals.fan_in,
                "fan_out": self.signals.fan_out,
                "churn_count": self.signals.churn_count,
                "coverage_ratio": self.signals.coverage_ratio,
            },
        }


def _classify_severity(score: float) -> Severity:
    if score >= 0.75:
        return Severity.CRITICAL
    if score >= 0.55:
        return Severity.HIGH
    if score >= 0.30:
        return Severity.MEDIUM
    return Severity.LOW


def _saturating_norm(value: float, half_point: float) -> float:
    """Map non-negative values smoothly into ``[0, 1)`` using ``x / (x + half)``."""
    if value <= 0 or half_point <= 0:
        return 0.0
    return clamp(value / (value + half_point), 0.0, 1.0)


def _extract_module_key(file_path: str) -> str:
    clean = file_path.replace("\\", "/")
    if clean.startswith("src/"):
        clean = clean[4:]
    if clean.endswith(".py"):
        clean = clean[:-3]
    parts = [p for p in clean.split("/") if p]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class RiskRanker:
    """Compute and rank file-level change risk scores across a repository."""

    def __init__(self, weights: RiskWeights | None = None) -> None:
        self.weights = weights or RiskWeights()

    def rank_repository(
        self,
        repo_index: RepositoryIndex,
        *,
        dep_map: DependencyMap | None = None,
        churn_counts: Mapping[str, int] | None = None,
        coverage_by_file: Mapping[str, float] | None = None,
        top_n: int | None = None,
    ) -> list[RiskAssessment]:
        active_dep_map = dep_map if dep_map is not None else DependencyMapper().build(repo_index)
        dep_metrics = active_dep_map.metrics()
        churn = churn_counts or {}
        coverage = coverage_by_file or {}

        assessments: list[RiskAssessment] = []
        for path, file_index in repo_index.files.items():
            mod_key = _extract_module_key(path)
            metrics = dep_metrics.get(mod_key)
            signals = self._collect_signals(
                file_index=file_index,
                fan_in=metrics.fan_in if metrics else 0,
                fan_out=metrics.fan_out if metrics else 0,
                churn_count=churn.get(path, 0),
                coverage_ratio=coverage.get(path),
            )
            assessments.append(self.score_signals(signals))

        assessments.sort(key=lambda item: (-item.score, item.file_path))
        if top_n is not None:
            return assessments[: max(0, top_n)]
        return assessments

    def _collect_signals(
        self,
        *,
        file_index: FileIndex,
        fan_in: int,
        fan_out: int,
        churn_count: int,
        coverage_ratio: float | None,
    ) -> FileRiskSignals:
        complexities = [sym.complexity for sym in file_index.symbols] or [1]
        max_c = max(complexities)
        avg_c = sum(complexities) / len(complexities)
        return FileRiskSignals(
            file_path=file_index.path,
            line_count=file_index.line_count,
            symbol_count=len(file_index.symbols),
            max_complexity=max_c,
            avg_complexity=avg_c,
            fan_in=fan_in,
            fan_out=fan_out,
            churn_count=max(0, churn_count),
            coverage_ratio=clamp(coverage_ratio, 0.0, 1.0) if coverage_ratio is not None else None,
        )

    def score_signals(self, signals: FileRiskSignals) -> RiskAssessment:
        c_max = _saturating_norm(max(0, signals.max_complexity - 1), 10.0)
        c_avg = _saturating_norm(max(0.0, signals.avg_complexity - 1.0), 6.0)
        complexity_score = 0.65 * c_max + 0.35 * c_avg

        size_score = _saturating_norm(math.sqrt(max(0, signals.line_count)), 20.0)
        coupling_score = _saturating_norm(signals.fan_in * 1.4 + signals.fan_out * 0.6, 8.0)
        churn_score = _saturating_norm(signals.churn_count, 5.0)
        gap_score = 1.0 - signals.coverage_ratio if signals.coverage_ratio is not None else 0.5

        w = self.weights
        denom = w.total() or 1.0
        composite = (
            complexity_score * w.complexity
            + size_score * w.size
            + coupling_score * w.coupling
            + churn_score * w.churn
            + gap_score * w.coverage_gap
        ) / denom
        score = clamp(composite, 0.0, 1.0)

        reasons: list[str] = []
        if signals.max_complexity >= 10:
            reasons.append(f"high max cyclomatic complexity ({signals.max_complexity})")
        if signals.fan_in >= 4:
            reasons.append(f"high afferent coupling (fan_in={signals.fan_in})")
        if signals.churn_count >= 5:
            reasons.append(f"frequent recent changes ({signals.churn_count} commits)")
        if signals.line_count >= 300:
            reasons.append(f"large file ({signals.line_count} lines)")
        if signals.coverage_ratio is not None and signals.coverage_ratio < 0.6:
            reasons.append(f"low test coverage ({signals.coverage_ratio:.0%})")

        return RiskAssessment(
            file_path=signals.file_path,
            score=score,
            severity=_classify_severity(score),
            signals=signals,
            factors={
                "complexity": complexity_score,
                "size": size_score,
                "coupling": coupling_score,
                "churn": churn_score,
                "coverage_gap": gap_score,
            },
            reasons=tuple(reasons),
        )


__all__ = [
    "FileRiskSignals",
    "RiskAssessment",
    "RiskRanker",
    "RiskWeights",
]
