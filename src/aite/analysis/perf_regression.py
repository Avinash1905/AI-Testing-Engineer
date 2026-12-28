"""Statistical performance regression detection for test and benchmark suites."""

from __future__ import annotations

from dataclasses import dataclass
import math
import statistics
from typing import Mapping, Sequence


@dataclass(frozen=True, slots=True)
class BenchmarkSummary:
    """Descriptive statistics computed over a series of duration/metric samples."""

    name: str
    count: int
    mean: float
    stdev: float
    median: float
    p95: float
    minimum: float
    maximum: float


@dataclass(frozen=True, slots=True)
class RegressionFinding:
    """Comparison outcome between baseline and candidate measurements."""

    metric: str
    severity: str
    baseline: BenchmarkSummary
    candidate: BenchmarkSummary
    mean_delta_pct: float
    p95_delta_pct: float
    welch_t: float
    cohens_d: float
    explanation: str

    @property
    def is_regression(self) -> bool:
        return self.severity in {"warning", "critical"}


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute linearly interpolated percentile in [0, 100]."""
    if not values:
        raise ValueError("percentile requires at least one value")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (max(0.0, min(100.0, pct)) / 100.0) * (len(ordered) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return float(ordered[low])
    weight = rank - low
    return float(ordered[low] * (1.0 - weight) + ordered[high] * weight)


def summarize_samples(name: str, samples: Sequence[float]) -> BenchmarkSummary:
    """Summarize raw numeric samples into core central and tail metrics."""
    if not samples:
        raise ValueError(f"Metric '{name}' has no samples")
    values = [float(s) for s in samples]
    mean = statistics.fmean(values)
    stdev = statistics.stdev(values) if len(values) >= 2 else 0.0
    return BenchmarkSummary(
        name=name,
        count=len(values),
        mean=round(mean, 4),
        stdev=round(stdev, 4),
        median=round(statistics.median(values), 4),
        p95=round(percentile(values, 95.0), 4),
        minimum=round(min(values), 4),
        maximum=round(max(values), 4),
    )


def welch_t_statistic(baseline: BenchmarkSummary, candidate: BenchmarkSummary) -> float:
    """Compute Welch's two-sample t-statistic (positive means candidate is slower)."""
    var_b = (baseline.stdev ** 2) / baseline.count if baseline.count > 0 else 0.0
    var_c = (candidate.stdev ** 2) / candidate.count if candidate.count > 0 else 0.0
    denom = math.sqrt(var_b + var_c)
    if denom == 0.0:
        return 0.0 if candidate.mean == baseline.mean else math.copysign(math.inf, candidate.mean - baseline.mean)
    return (candidate.mean - baseline.mean) / denom


def cohens_d(baseline: BenchmarkSummary, candidate: BenchmarkSummary) -> float:
    """Compute pooled effect size (Cohen's d)."""
    if baseline.count < 2 and candidate.count < 2:
        return 0.0
    df = max(1, baseline.count + candidate.count - 2)
    pooled_var = (
        max(0, baseline.count - 1) * (baseline.stdev ** 2)
        + max(0, candidate.count - 1) * (candidate.stdev ** 2)
    ) / df
    pooled_sd = math.sqrt(pooled_var)
    if pooled_sd == 0.0:
        return 0.0
    return (candidate.mean - baseline.mean) / pooled_sd


class PerformanceRegressionDetector:
    """Flags statistically meaningful slowdowns between baseline and candidate runs."""

    def __init__(
        self,
        warning_pct: float = 0.10,
        critical_pct: float = 0.25,
        min_samples: int = 3,
        min_t_score: float = 1.96,
        min_abs_delta: float = 0.0,
    ) -> None:
        self.warning_pct = warning_pct
        self.critical_pct = critical_pct
        self.min_samples = max(1, min_samples)
        self.min_t_score = min_t_score
        self.min_abs_delta = min_abs_delta

    def compare_metric(
        self,
        metric: str,
        baseline_samples: Sequence[float],
        candidate_samples: Sequence[float],
    ) -> RegressionFinding:
        """Evaluate a single benchmark metric for regression or improvement."""
        base = summarize_samples(metric, baseline_samples)
        cand = summarize_samples(metric, candidate_samples)

        mean_delta = cand.mean - base.mean
        mean_pct = (mean_delta / base.mean) if base.mean > 0 else 0.0
        p95_pct = ((cand.p95 - base.p95) / base.p95) if base.p95 > 0 else 0.0
        t_score = welch_t_statistic(base, cand)
        effect = cohens_d(base, cand)

        if base.count < self.min_samples or cand.count < self.min_samples:
            severity = "insufficient_data"
            explanation = (
                f"Need at least {self.min_samples} samples per side "
                f"(got {base.count} baseline, {cand.count} candidate)."
            )
        elif (
            mean_delta >= self.min_abs_delta
            and max(mean_pct, p95_pct) >= self.critical_pct
            and (t_score >= self.min_t_score or abs(effect) >= 0.8)
        ):
            severity = "critical"
            explanation = (
                f"Critical slowdown: mean {mean_pct * 100:+.1f}%, "
                f"p95 {p95_pct * 100:+.1f}% (t={t_score:.2f}, d={effect:.2f})."
            )
        elif (
            mean_delta >= self.min_abs_delta
            and max(mean_pct, p95_pct) >= self.warning_pct
            and (t_score >= self.min_t_score or abs(effect) >= 0.5)
        ):
            severity = "warning"
            explanation = (
                f"Potential slowdown: mean {mean_pct * 100:+.1f}%, "
                f"p95 {p95_pct * 100:+.1f}% (t={t_score:.2f}, d={effect:.2f})."
            )
        elif mean_pct <= -self.warning_pct and t_score <= -self.min_t_score:
            severity = "improvement"
            explanation = (
                f"Performance improved: mean {mean_pct * 100:+.1f}%, "
                f"p95 {p95_pct * 100:+.1f}% (t={t_score:.2f})."
            )
        else:
            severity = "ok"
            explanation = (
                f"Within noise band: mean {mean_pct * 100:+.1f}%, "
                f"p95 {p95_pct * 100:+.1f}% (t={t_score:.2f})."
            )

        safe_t = 0.0 if math.isnan(t_score) else (999.0 if math.isinf(t_score) and t_score > 0 else (-999.0 if math.isinf(t_score) else round(t_score, 4)))
        return RegressionFinding(
            metric=metric,
            severity=severity,
            baseline=base,
            candidate=cand,
            mean_delta_pct=round(mean_pct, 4),
            p95_delta_pct=round(p95_pct, 4),
            welch_t=safe_t,
            cohens_d=round(effect, 4),
            explanation=explanation,
        )

    def compare_suites(
        self,
        baseline: Mapping[str, Sequence[float]],
        candidate: Mapping[str, Sequence[float]],
    ) -> list[RegressionFinding]:
        """Compare all metrics present in both baseline and candidate mappings."""
        shared = sorted(set(baseline) & set(candidate))
        findings = [
            self.compare_metric(name, baseline[name], candidate[name]) for name in shared
        ]
        order = {"critical": 0, "warning": 1, "ok": 2, "improvement": 3, "insufficient_data": 4}
        findings.sort(key=lambda f: (order.get(f.severity, 9), -f.mean_delta_pct, f.metric))
        return findings
