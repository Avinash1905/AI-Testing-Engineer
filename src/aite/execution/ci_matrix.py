"""CI matrix planner with execution time estimation and runner cost modeling."""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence


@dataclass(frozen=True, slots=True)
class RunnerProfile:
    """Billing and startup characteristics for a CI runner OS/size."""

    name: str
    cost_per_minute_usd: float
    setup_overhead_seconds: float = 45.0
    rounding_minutes: int = 1

    def __post_init__(self) -> None:
        if self.cost_per_minute_usd < 0:
            raise ValueError("cost_per_minute_usd cannot be negative")
        if self.setup_overhead_seconds < 0:
            raise ValueError("setup_overhead_seconds cannot be negative")
        if self.rounding_minutes < 1:
            raise ValueError("rounding_minutes must be >= 1")

    def billable_minutes(self, runtime_seconds: float) -> int:
        """Return rounded-up billable minutes including setup overhead."""
        total_seconds = max(0.0, runtime_seconds) + self.setup_overhead_seconds
        raw_minutes = total_seconds / 60.0
        blocks = math.ceil(raw_minutes / self.rounding_minutes)
        return max(self.rounding_minutes, blocks * self.rounding_minutes)

    def estimate_cost(self, runtime_seconds: float) -> float:
        """Return estimated USD cost for a single job execution."""
        return round(self.billable_minutes(runtime_seconds) * self.cost_per_minute_usd, 6)


DEFAULT_RUNNER_PROFILES: dict[str, RunnerProfile] = {
    "ubuntu-latest": RunnerProfile("ubuntu-latest", cost_per_minute_usd=0.008, setup_overhead_seconds=35.0),
    "windows-latest": RunnerProfile("windows-latest", cost_per_minute_usd=0.016, setup_overhead_seconds=65.0),
    "macos-latest": RunnerProfile("macos-latest", cost_per_minute_usd=0.080, setup_overhead_seconds=55.0),
}


@dataclass(frozen=True, slots=True)
class MatrixJob:
    """Single materialized job entry in a CI matrix plan."""

    job_id: str
    runner: str
    python_version: str
    shard_index: int
    total_shards: int
    estimated_runtime_seconds: float
    billable_minutes: int
    estimated_cost_usd: float
    extras: Mapping[str, str] = field(default_factory=dict)

    def to_github_dict(self) -> dict[str, object]:
        """Convert to a GitHub Actions matrix ``include`` entry."""
        payload: dict[str, object] = {
            "os": self.runner,
            "python-version": self.python_version,
            "shard": f"{self.shard_index + 1}/{self.total_shards}",
            "shard_index": self.shard_index,
            "total_shards": self.total_shards,
        }
        payload.update(self.extras)
        return payload


@dataclass(frozen=True, slots=True)
class MatrixPlan:
    """Complete CI matrix plan with cost, duration, and wall-clock summaries."""

    jobs: tuple[MatrixJob, ...]
    max_concurrency: int

    @property
    def total_jobs(self) -> int:
        return len(self.jobs)

    @property
    def total_billable_minutes(self) -> int:
        return sum(j.billable_minutes for j in self.jobs)

    @property
    def total_cost_usd(self) -> float:
        return round(sum(j.estimated_cost_usd for j in self.jobs), 4)

    @property
    def estimated_wall_minutes(self) -> float:
        """Approximate wall-clock completion time using wave scheduling."""
        if not self.jobs:
            return 0.0
        durations = sorted((j.estimated_runtime_seconds for j in self.jobs), reverse=True)
        slots = [0.0 for _ in range(max(1, self.max_concurrency))]
        for duration in durations:
            idx = slots.index(min(slots))
            slots[idx] += duration
        return round(max(slots) / 60.0, 2)

    def to_github_matrix(self) -> dict[str, object]:
        """Serialize as a GitHub Actions ``strategy.matrix`` JSON object."""
        return {"include": [job.to_github_dict() for job in self.jobs]}

    def to_json(self) -> str:
        """Render the GitHub Actions matrix object as formatted JSON."""
        return json.dumps(self.to_github_matrix(), indent=2)


class CIMatrixPlanner:
    """Expands CI matrix axes and optimizes shard counts against budget targets."""

    def __init__(
        self,
        profiles: Mapping[str, RunnerProfile] | None = None,
        max_concurrency: int = 20,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        self._profiles = dict(profiles or DEFAULT_RUNNER_PROFILES)
        self._max_concurrency = max_concurrency

    def _profile_for(self, runner: str) -> RunnerProfile:
        profile = self._profiles.get(runner)
        if profile is None:
            raise KeyError(f"Unknown runner profile: {runner!r}")
        return profile

    def plan(
        self,
        runners: Sequence[str],
        python_versions: Sequence[str],
        suite_duration_seconds: float,
        shards_per_combo: int = 1,
        extra_axes: Mapping[str, Sequence[str]] | None = None,
        exclude: Callable[[str, str, Mapping[str, str]], bool] | None = None,
        speed_factors: Mapping[str, float] | None = None,
    ) -> MatrixPlan:
        """Build a :class:`MatrixPlan` across runners, Python versions, and shards."""
        if shards_per_combo < 1:
            raise ValueError("shards_per_combo must be >= 1")
        if suite_duration_seconds < 0:
            raise ValueError("suite_duration_seconds cannot be negative")

        factors = dict(speed_factors or {})
        axes_items = list((extra_axes or {}).items())
        axis_names = [name for name, _ in axes_items]
        axis_values = [list(vals) for _, vals in axes_items] or [()]

        jobs: list[MatrixJob] = []
        for runner, py_ver in itertools.product(runners, python_versions):
            profile = self._profile_for(runner)
            factor = factors.get(runner, 1.0)
            for combo in itertools.product(*axis_values) if axes_items else [()]:
                extras = dict(zip(axis_names, combo))
                if exclude is not None and exclude(runner, py_ver, extras):
                    continue
                shard_runtime = (suite_duration_seconds * factor) / shards_per_combo
                billable = profile.billable_minutes(shard_runtime)
                cost = profile.estimate_cost(shard_runtime)
                extra_slug = "-".join(f"{k}={v}" for k, v in extras.items())
                for shard_idx in range(shards_per_combo):
                    base_id = f"{runner}-py{py_ver}"
                    if extra_slug:
                        base_id = f"{base_id}-{extra_slug}"
                    job_id = f"{base_id}-s{shard_idx + 1}of{shards_per_combo}"
                    jobs.append(
                        MatrixJob(
                            job_id=job_id,
                            runner=runner,
                            python_version=py_ver,
                            shard_index=shard_idx,
                            total_shards=shards_per_combo,
                            estimated_runtime_seconds=round(shard_runtime, 2),
                            billable_minutes=billable,
                            estimated_cost_usd=cost,
                            extras=extras,
                        )
                    )

        return MatrixPlan(jobs=tuple(jobs), max_concurrency=self._max_concurrency)

    def recommend_shards(
        self,
        runner: str,
        suite_duration_seconds: float,
        target_job_minutes: float = 5.0,
        max_shards: int = 16,
    ) -> int:
        """Suggest the smallest shard count keeping job runtime under ``target_job_minutes``."""
        if target_job_minutes <= 0:
            raise ValueError("target_job_minutes must be positive")
        profile = self._profile_for(runner)
        target_seconds = target_job_minutes * 60.0
        usable_seconds = max(10.0, target_seconds - profile.setup_overhead_seconds)
        needed = math.ceil(max(0.0, suite_duration_seconds) / usable_seconds)
        return max(1, min(max_shards, needed))
