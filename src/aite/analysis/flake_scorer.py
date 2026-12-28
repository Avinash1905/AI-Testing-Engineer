"""Flakiness feature extraction and probabilistic scoring from test histories."""

from __future__ import annotations

from dataclasses import dataclass
import math
import statistics
from typing import Iterable, Sequence

_PASS_STATUSES = frozenset({"passed", "pass", "ok", "success"})
_FAIL_STATUSES = frozenset({"failed", "fail", "error", "timeout"})


@dataclass(frozen=True, slots=True)
class TestOutcome:
    """Single historical execution outcome for a test case."""

    test_id: str
    status: str
    duration_ms: float
    run_index: int
    retried: bool = False
    error_signature: str = ""
    commit_sha: str = ""

    @property
    def is_pass(self) -> bool:
        return self.status.lower() in _PASS_STATUSES

    @property
    def is_fail(self) -> bool:
        return self.status.lower() in _FAIL_STATUSES


@dataclass(frozen=True, slots=True)
class FlakeFeatures:
    """Extracted statistical features summarizing a test's stability."""

    test_id: str
    total_runs: int
    pass_count: int
    fail_count: int
    flip_rate: float
    retry_recovery_rate: float
    same_commit_conflict_rate: float
    duration_cv: float
    distinct_error_signatures: int


@dataclass(frozen=True, slots=True)
class FlakeScore:
    """Final flakiness score, label, and contributing reasons for a test."""

    test_id: str
    score: float
    classification: str
    features: FlakeFeatures
    reasons: tuple[str, ...]

    @property
    def is_flaky(self) -> bool:
        return self.classification in {"flaky", "likely_flaky"}


class FlakeScorer:
    """Extracts stability features and computes weighted flakiness scores."""

    def __init__(
        self,
        min_runs: int = 3,
        flaky_threshold: float = 0.55,
        likely_threshold: float = 0.30,
    ) -> None:
        self.min_runs = max(2, min_runs)
        self.flaky_threshold = flaky_threshold
        self.likely_threshold = likely_threshold

    def extract_features(self, test_id: str, outcomes: Sequence[TestOutcome]) -> FlakeFeatures:
        """Compute flakiness indicators for a sequence of outcomes of one test."""
        ordered = sorted(
            (o for o in outcomes if o.is_pass or o.is_fail),
            key=lambda o: o.run_index,
        )
        total = len(ordered)
        passes = sum(1 for o in ordered if o.is_pass)
        fails = sum(1 for o in ordered if o.is_fail)

        if total <= 1:
            return FlakeFeatures(
                test_id=test_id,
                total_runs=total,
                pass_count=passes,
                fail_count=fails,
                flip_rate=0.0,
                retry_recovery_rate=0.0,
                same_commit_conflict_rate=0.0,
                duration_cv=0.0,
                distinct_error_signatures=0,
            )

        flips = sum(
            1 for prev, curr in zip(ordered, ordered[1:]) if prev.is_pass != curr.is_pass
        )
        flip_rate = flips / (total - 1)

        retries = [o for o in ordered if o.retried]
        retry_recovery_rate = (
            sum(1 for o in retries if o.is_pass) / len(retries) if retries else 0.0
        )

        by_commit: dict[str, set[bool]] = {}
        for outcome in ordered:
            if outcome.commit_sha:
                by_commit.setdefault(outcome.commit_sha, set()).add(outcome.is_pass)
        if by_commit:
            conflicts = sum(1 for states in by_commit.values() if len(states) > 1)
            same_commit_conflict_rate = conflicts / len(by_commit)
        else:
            same_commit_conflict_rate = 0.0

        durations = [max(0.0, o.duration_ms) for o in ordered]
        mean_dur = statistics.fmean(durations)
        if mean_dur > 0 and len(durations) >= 2:
            duration_cv = statistics.pstdev(durations) / mean_dur
        else:
            duration_cv = 0.0

        distinct_sigs = len({o.error_signature for o in ordered if o.is_fail and o.error_signature})

        return FlakeFeatures(
            test_id=test_id,
            total_runs=total,
            pass_count=passes,
            fail_count=fails,
            flip_rate=round(flip_rate, 4),
            retry_recovery_rate=round(retry_recovery_rate, 4),
            same_commit_conflict_rate=round(same_commit_conflict_rate, 4),
            duration_cv=round(duration_cv, 4),
            distinct_error_signatures=distinct_sigs,
        )

    def score_test(self, test_id: str, outcomes: Sequence[TestOutcome]) -> FlakeScore:
        """Score a single test from its execution history."""
        features = self.extract_features(test_id, outcomes)
        reasons: list[str] = []

        if features.total_runs < self.min_runs:
            return FlakeScore(
                test_id=test_id,
                score=0.0,
                classification="insufficient_data",
                features=features,
                reasons=(f"Only {features.total_runs} valid run(s); minimum is {self.min_runs}.",),
            )

        if features.fail_count == 0:
            return FlakeScore(
                test_id=test_id,
                score=0.0,
                classification="stable",
                features=features,
                reasons=("All recorded runs passed.",),
            )

        if features.pass_count == 0:
            return FlakeScore(
                test_id=test_id,
                score=0.05,
                classification="consistently_failing",
                features=features,
                reasons=("All recorded runs failed; likely a deterministic defect.",),
            )

        entropy = self._binary_entropy(features.pass_count / features.total_runs)
        jitter = min(1.0, features.duration_cv / 1.5)
        sig_diversity = min(1.0, max(0, features.distinct_error_signatures - 1) / 3.0)

        raw_score = (
            0.35 * features.flip_rate
            + 0.25 * features.same_commit_conflict_rate
            + 0.20 * features.retry_recovery_rate
            + 0.10 * entropy
            + 0.05 * jitter
            + 0.05 * sig_diversity
        )
        score = round(min(1.0, max(0.0, raw_score)), 4)

        if features.flip_rate >= 0.25:
            reasons.append(f"High pass/fail flip rate ({features.flip_rate:.2f}).")
        if features.same_commit_conflict_rate > 0:
            reasons.append(
                f"Conflicting outcomes on identical commits ({features.same_commit_conflict_rate:.2f})."
            )
        if features.retry_recovery_rate > 0:
            reasons.append(f"Recovered on retry ({features.retry_recovery_rate:.2f} rate).")
        if features.duration_cv >= 0.75:
            reasons.append(f"High duration variance (CV={features.duration_cv:.2f}).")
        if features.distinct_error_signatures > 1:
            reasons.append(
                f"Multiple distinct failure signatures ({features.distinct_error_signatures})."
            )

        if score >= self.flaky_threshold:
            label = "flaky"
        elif score >= self.likely_threshold:
            label = "likely_flaky"
        else:
            label = "unstable"

        return FlakeScore(
            test_id=test_id,
            score=score,
            classification=label,
            features=features,
            reasons=tuple(reasons) or ("Mixed pass/fail history observed.",),
        )

    def score_all(self, outcomes: Iterable[TestOutcome]) -> list[FlakeScore]:
        """Group outcomes by test ID and return scores sorted highest-risk first."""
        grouped: dict[str, list[TestOutcome]] = {}
        for outcome in outcomes:
            grouped.setdefault(outcome.test_id, []).append(outcome)
        results = [self.score_test(tid, group) for tid, group in grouped.items()]
        results.sort(key=lambda s: (-s.score, s.test_id))
        return results

    @staticmethod
    def _binary_entropy(probability: float) -> float:
        if probability <= 0.0 or probability >= 1.0:
            return 0.0
        return -(
            probability * math.log2(probability)
            + (1.0 - probability) * math.log2(1.0 - probability)
        )
