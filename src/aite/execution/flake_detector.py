"""Statistical flakiness detection using flip rates, entropy, and Wilson intervals."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping, Sequence

from aite.execution.base import ExecutionStatus, TestResult


class FlakeClassification(str, Enum):
    """Stability classification assigned to a test based on run history."""

    INSUFFICIENT_DATA = "insufficient_data"
    STABLE_PASS = "stable_pass"
    STABLE_FAIL = "stable_fail"
    FLAKY = "flaky"
    SUSPECT = "suspect"


@dataclass(frozen=True, slots=True)
class FlakeDetectorConfig:
    """Thresholds controlling flakiness classification."""

    window_size: int = 20
    min_samples: int = 5
    flaky_flip_rate: float = 0.20
    suspect_flip_rate: float = 0.08
    z_score: float = 1.96
    min_mixed_runs: int = 2

    def __post_init__(self) -> None:
        if self.window_size < 2:
            raise ValueError("window_size must be >= 2")
        if self.min_samples < 2 or self.min_samples > self.window_size:
            raise ValueError("min_samples must be in [2, window_size]")
        if not 0.0 < self.suspect_flip_rate <= self.flaky_flip_rate <= 1.0:
            raise ValueError("flip rate thresholds must satisfy 0 < suspect <= flaky <= 1")


@dataclass(frozen=True, slots=True)
class FlakeAssessment:
    """Computed statistical flakiness profile for a single test."""

    node_id: str
    classification: FlakeClassification
    sample_count: int
    pass_count: int
    fail_count: int
    flip_count: int
    flip_rate: float
    entropy: float
    pass_rate: float
    wilson_lower: float
    wilson_upper: float
    flake_score: float

    @property
    def is_flaky(self) -> bool:
        return self.classification == FlakeClassification.FLAKY


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Compute the Wilson score confidence interval for a binomial proportion."""
    if total <= 0:
        return (0.0, 1.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


def binary_entropy(pass_rate: float) -> float:
    """Return Shannon entropy in bits for a Bernoulli outcome in ``[0, 1]``."""
    if pass_rate <= 0.0 or pass_rate >= 1.0:
        return 0.0
    fail_rate = 1.0 - pass_rate
    return -(pass_rate * math.log2(pass_rate) + fail_rate * math.log2(fail_rate))


def count_flips(outcomes: Sequence[bool]) -> int:
    """Count adjacent pass/fail transitions in chronological outcome order."""
    if len(outcomes) < 2:
        return 0
    return sum(1 for prev, curr in zip(outcomes, outcomes[1:]) if prev != curr)


class FlakeDetector:
    """Tracks sliding-window test outcomes and identifies flaky tests."""

    def __init__(self, config: FlakeDetectorConfig | None = None) -> None:
        self._config = config or FlakeDetectorConfig()
        self._history: dict[str, deque[bool]] = {}

    @property
    def config(self) -> FlakeDetectorConfig:
        return self._config

    def record_outcome(self, node_id: str, passed: bool) -> None:
        """Append a single boolean outcome for ``node_id``."""
        window = self._history.get(node_id)
        if window is None:
            window = deque(maxlen=self._config.window_size)
            self._history[node_id] = window
        window.append(bool(passed))

    def record_result(self, result: TestResult) -> None:
        """Record a :class:`TestResult`, ignoring skipped tests."""
        if result.status == ExecutionStatus.SKIPPED:
            return
        self.record_outcome(result.node_id, result.passed)

    def record_results(self, results: Iterable[TestResult]) -> None:
        """Record multiple test results in chronological order."""
        for result in results:
            self.record_result(result)

    def history_for(self, node_id: str) -> tuple[bool, ...]:
        """Return recorded chronological outcomes for ``node_id``."""
        window = self._history.get(node_id)
        return tuple(window) if window is not None else ()

    def assess(self, node_id: str) -> FlakeAssessment:
        """Compute a :class:`FlakeAssessment` for ``node_id``."""
        outcomes = self.history_for(node_id)
        n = len(outcomes)
        pass_count = sum(1 for ok in outcomes if ok)
        fail_count = n - pass_count
        flips = count_flips(outcomes)
        flip_rate = (flips / (n - 1)) if n >= 2 else 0.0
        pass_rate = (pass_count / n) if n > 0 else 0.0
        entropy = binary_entropy(pass_rate)
        low, high = wilson_interval(pass_count, n, z=self._config.z_score)

        # Blend flip rate and entropy into a [0, 1] flakiness score.
        flake_score = min(1.0, (0.65 * flip_rate) + (0.35 * entropy))
        classification = self._classify(n, pass_count, fail_count, flip_rate, entropy)

        return FlakeAssessment(
            node_id=node_id,
            classification=classification,
            sample_count=n,
            pass_count=pass_count,
            fail_count=fail_count,
            flip_count=flips,
            flip_rate=round(flip_rate, 4),
            entropy=round(entropy, 4),
            pass_rate=round(pass_rate, 4),
            wilson_lower=round(low, 4),
            wilson_upper=round(high, 4),
            flake_score=round(flake_score, 4),
        )

    def _classify(
        self,
        sample_count: int,
        pass_count: int,
        fail_count: int,
        flip_rate: float,
        entropy: float,
    ) -> FlakeClassification:
        if sample_count < self._config.min_samples:
            return FlakeClassification.INSUFFICIENT_DATA
        if fail_count == 0:
            return FlakeClassification.STABLE_PASS
        if pass_count == 0:
            return FlakeClassification.STABLE_FAIL

        mixed_enough = min(pass_count, fail_count) >= self._config.min_mixed_runs
        if flip_rate >= self._config.flaky_flip_rate and (mixed_enough or entropy >= 0.7):
            return FlakeClassification.FLAKY
        if flip_rate >= self._config.suspect_flip_rate or (mixed_enough and entropy >= 0.45):
            return FlakeClassification.SUSPECT
        return FlakeClassification.SUSPECT if pass_count > 0 and fail_count > 0 else FlakeClassification.STABLE_PASS

    def assess_all(self) -> dict[str, FlakeAssessment]:
        """Return assessments for every tracked test node ID."""
        return {node_id: self.assess(node_id) for node_id in sorted(self._history)}

    def flaky_tests(self, include_suspect: bool = False) -> list[FlakeAssessment]:
        """Return tests ranked by descending ``flake_score``."""
        allowed = {FlakeClassification.FLAKY}
        if include_suspect:
            allowed.add(FlakeClassification.SUSPECT)
        matches = [
            assessment
            for assessment in self.assess_all().values()
            if assessment.classification in allowed
        ]
        matches.sort(key=lambda a: (-a.flake_score, a.node_id))
        return matches

    def export_state(self) -> dict[str, list[bool]]:
        """Serialize sliding windows to a JSON-compatible dictionary."""
        return {node_id: list(window) for node_id, window in sorted(self._history.items())}

    def import_state(self, state: Mapping[str, Sequence[bool]]) -> None:
        """Restore sliding windows from a serialized dictionary."""
        for node_id, values in state.items():
            window = deque(maxlen=self._config.window_size)
            for item in values[-self._config.window_size :]:
                window.append(bool(item))
            self._history[node_id] = window
