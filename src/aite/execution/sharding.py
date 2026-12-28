"""Duration-balanced test sharding using LPT bin packing and affinity keys."""

from __future__ import annotations

import hashlib
import heapq
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

from aite.execution.base import TestCaseSpec, TestResult


@dataclass(frozen=True, slots=True)
class TestShard:
    """Single shard assignment produced by :class:`ShardPlanner`."""

    index: int
    total_shards: int
    specs: tuple[TestCaseSpec, ...]
    estimated_duration_ms: float

    @property
    def node_ids(self) -> tuple[str, ...]:
        """Return test node IDs contained in this shard."""
        return tuple(spec.node_id for spec in self.specs)

    def __len__(self) -> int:
        return len(self.specs)


@dataclass(frozen=True, slots=True)
class ShardPlan:
    """Complete sharding plan and balance diagnostics."""

    shards: tuple[TestShard, ...]

    @property
    def total_estimated_ms(self) -> float:
        return sum(s.estimated_duration_ms for s in self.shards)

    @property
    def makespan_ms(self) -> float:
        """Return the estimated duration of the heaviest shard."""
        return max((s.estimated_duration_ms for s in self.shards), default=0.0)

    @property
    def imbalance_ratio(self) -> float:
        """Return ``makespan / ideal_average`` (1.0 indicates perfect balance)."""
        if not self.shards or self.total_estimated_ms == 0:
            return 1.0
        ideal = self.total_estimated_ms / len(self.shards)
        return self.makespan_ms / ideal

    def get_shard(self, shard_index: int) -> TestShard:
        """Retrieve a shard by its zero-based index."""
        if not 0 <= shard_index < len(self.shards):
            raise IndexError(f"shard_index {shard_index} out of range [0, {len(self.shards)})")
        return self.shards[shard_index]


class DurationHistory:
    """Exponential moving average store for historical test durations."""

    def __init__(
        self,
        durations_ms: Mapping[str, float] | None = None,
        alpha: float = 0.35,
    ) -> None:
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha must be in (0.0, 1.0]")
        self._durations: dict[str, float] = dict(durations_ms or {})
        self._alpha = alpha

    def estimate(self, spec: TestCaseSpec) -> float:
        """Return historical duration estimate or fallback to ``spec`` default."""
        return self._durations.get(spec.node_id, spec.expected_duration_ms)

    def record(self, node_id: str, duration_ms: float) -> None:
        """Update stored duration estimate with a new observation."""
        clamped = max(0.0, duration_ms)
        if node_id not in self._durations:
            self._durations[node_id] = clamped
        else:
            prev = self._durations[node_id]
            self._durations[node_id] = (self._alpha * clamped) + ((1.0 - self._alpha) * prev)

    def record_results(self, results: Iterable[TestResult]) -> None:
        """Bulk-update duration history from executed test results."""
        for result in results:
            self.record(result.node_id, result.duration_ms)

    def snapshot(self) -> dict[str, float]:
        """Return a shallow copy of recorded durations."""
        return dict(self._durations)

    def save(self, path: Path) -> None:
        """Persist duration history as sorted JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: round(v, 3) for k, v in sorted(self._durations.items())}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path, alpha: float = 0.35) -> DurationHistory:
        """Load duration history from JSON; return empty store if missing."""
        if not path.exists():
            return cls(alpha=alpha)
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls({str(k): float(v) for k, v in raw.items()}, alpha=alpha)


def _stable_tie_breaker(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class _AffinityBucket:
    key: str
    specs: list[TestCaseSpec] = field(default_factory=list)
    total_ms: float = 0.0


class ShardPlanner:
    """Partitions tests across shards using LPT (Longest Processing Time) packing.

    Optional ``affinity_fn`` keeps related tests (such as tests sharing a
    module fixture or database schema) co-located on the same shard.
    """

    def __init__(
        self,
        history: DurationHistory | None = None,
        affinity_fn: Callable[[TestCaseSpec], str] | None = None,
    ) -> None:
        self._history = history or DurationHistory()
        self._affinity_fn = affinity_fn

    def plan(self, specs: Sequence[TestCaseSpec], total_shards: int) -> ShardPlan:
        """Compute a balanced :class:`ShardPlan` across ``total_shards``."""
        if total_shards < 1:
            raise ValueError("total_shards must be >= 1")

        buckets = self._build_buckets(specs)
        # Sort heaviest first with deterministic tie-breaking.
        buckets.sort(key=lambda b: (-b.total_ms, _stable_tie_breaker(b.key)))

        shard_specs: list[list[TestCaseSpec]] = [[] for _ in range(total_shards)]
        shard_loads: list[float] = [0.0 for _ in range(total_shards)]
        heap: list[tuple[float, int]] = [(0.0, idx) for idx in range(total_shards)]
        heapq.heapify(heap)

        for bucket in buckets:
            load, shard_idx = heapq.heappop(heap)
            shard_specs[shard_idx].extend(bucket.specs)
            new_load = load + bucket.total_ms
            shard_loads[shard_idx] = new_load
            heapq.heappush(heap, (new_load, shard_idx))

        shards = tuple(
            TestShard(
                index=idx,
                total_shards=total_shards,
                specs=tuple(sorted(items, key=lambda s: s.node_id)),
                estimated_duration_ms=round(shard_loads[idx], 3),
            )
            for idx, items in enumerate(shard_specs)
        )
        return ShardPlan(shards=shards)

    def _build_buckets(self, specs: Sequence[TestCaseSpec]) -> list[_AffinityBucket]:
        if self._affinity_fn is None:
            return [
                _AffinityBucket(
                    key=spec.node_id,
                    specs=[spec],
                    total_ms=self._history.estimate(spec),
                )
                for spec in specs
            ]

        grouped: dict[str, _AffinityBucket] = {}
        for spec in specs:
            key = self._affinity_fn(spec)
            bucket = grouped.get(key)
            if bucket is None:
                bucket = _AffinityBucket(key=key)
                grouped[key] = bucket
            bucket.specs.append(spec)
            bucket.total_ms += self._history.estimate(spec)
        return list(grouped.values())

    def select_shard(
        self,
        specs: Sequence[TestCaseSpec],
        shard_index: int,
        total_shards: int,
    ) -> TestShard:
        """Convenience helper returning a single shard from the computed plan."""
        return self.plan(specs, total_shards).get_shard(shard_index)
