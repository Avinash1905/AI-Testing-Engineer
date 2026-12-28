"""Commit-range bisect planner with optional weighted midpoint selection."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Sequence


@dataclass(frozen=True, slots=True)
class CommitInfo:
    """Metadata for a single commit ordered oldest-to-newest."""

    sha: str
    summary: str = ""
    changed_files: tuple[str, ...] = ()
    weight: float = 1.0


@dataclass(frozen=True, slots=True)
class BisectStep:
    """Recorded evaluation verdict for a commit during bisection."""

    commit_sha: str
    verdict: str  # "good", "bad", "skip"
    note: str = ""


@dataclass(slots=True)
class BisectState:
    """Mutable state tracking the active bisection search window."""

    commits: tuple[CommitInfo, ...]
    low: int
    high: int
    skipped: set[int] = field(default_factory=set)
    history: list[BisectStep] = field(default_factory=list)

    @property
    def remaining_candidates(self) -> list[int]:
        """Indices strictly between `low` (known good) and `high` (known bad)."""
        return [idx for idx in range(self.low + 1, self.high) if idx not in self.skipped]

    @property
    def is_resolved(self) -> bool:
        """True when the first bad commit is isolated or only skipped commits remain."""
        return len(self.remaining_candidates) == 0

    @property
    def suspect_commit(self) -> CommitInfo | None:
        """Return the isolated bad commit once resolved, otherwise None."""
        if not self.is_resolved:
            return None
        return self.commits[self.high]

    @property
    def ambiguous_commits(self) -> tuple[CommitInfo, ...]:
        """Commits skipped inside the final unresolved range."""
        return tuple(
            self.commits[idx]
            for idx in range(self.low + 1, self.high)
            if idx in self.skipped
        )

    @property
    def estimated_steps_left(self) -> int:
        count = len(self.remaining_candidates)
        if count <= 0:
            return 0
        return math.ceil(math.log2(count + 1))


class BisectPlanner:
    """Plans minimal-step bisection probes across an ordered commit range."""

    def __init__(self, suspect_files: Sequence[str] = ()) -> None:
        self.suspect_files = {path.replace("\\", "/") for path in suspect_files}

    def start(
        self,
        commits: Sequence[CommitInfo],
        good_sha: str | None = None,
        bad_sha: str | None = None,
    ) -> BisectState:
        """Initialize a bisect session with commits ordered from oldest to newest."""
        if len(commits) < 2:
            raise ValueError("Bisect requires at least two commits (good and bad).")
        sha_to_idx = {commit.sha: idx for idx, commit in enumerate(commits)}
        low = sha_to_idx[good_sha] if good_sha is not None else 0
        high = sha_to_idx[bad_sha] if bad_sha is not None else len(commits) - 1
        if low >= high:
            raise ValueError("good_sha must precede bad_sha in commit order.")
        weighted = tuple(self._apply_file_affinity(commit) for commit in commits)
        return BisectState(commits=weighted, low=low, high=high)

    def next_probe(self, state: BisectState) -> CommitInfo | None:
        """Select the next commit to test using weighted midpoint search."""
        candidates = state.remaining_candidates
        if not candidates:
            return None
        if len(candidates) == 1:
            return state.commits[candidates[0]]

        total_weight = sum(max(0.01, state.commits[idx].weight) for idx in candidates)
        target = total_weight / 2.0
        cumulative = 0.0
        best_idx = candidates[len(candidates) // 2]
        best_diff = math.inf

        for idx in candidates:
            cumulative += max(0.01, state.commits[idx].weight)
            diff = abs(cumulative - target)
            if diff < best_diff:
                best_diff = diff
                best_idx = idx
        return state.commits[best_idx]

    def record(
        self,
        state: BisectState,
        commit_sha: str,
        verdict: str,
        note: str = "",
    ) -> BisectState:
        """Apply a probe verdict (`good`, `bad`, or `skip`) to the bisect state."""
        normalized = verdict.strip().lower()
        if normalized not in {"good", "bad", "skip"}:
            raise ValueError(f"Unsupported bisect verdict: {verdict!r}")
        idx = self._find_index(state, commit_sha)
        state.history.append(BisectStep(commit_sha=commit_sha, verdict=normalized, note=note))

        if normalized == "good":
            if idx >= state.high:
                raise ValueError("Commit marked good cannot be at or after known bad commit.")
            state.low = max(state.low, idx)
        elif normalized == "bad":
            if idx <= state.low:
                raise ValueError("Commit marked bad cannot be at or before known good commit.")
            state.high = min(state.high, idx)
        else:
            state.skipped.add(idx)
        return state

    def run_plan(self, state: BisectState, oracle: dict[str, str]) -> dict[str, object]:
        """Simulate a full bisect using a mapping of sha -> verdict."""
        while not state.is_resolved:
            probe = self.next_probe(state)
            if probe is None:
                break
            verdict = oracle.get(probe.sha, "skip")
            self.record(state, probe.sha, verdict)
        return {
            "suspect_sha": state.suspect_commit.sha if state.suspect_commit else None,
            "steps_taken": len(state.history),
            "ambiguous": [c.sha for c in state.ambiguous_commits],
            "history": [
                {"sha": step.commit_sha, "verdict": step.verdict} for step in state.history
            ],
        }

    def _apply_file_affinity(self, commit: CommitInfo) -> CommitInfo:
        base_weight = max(0.1, commit.weight)
        if not self.suspect_files or not commit.changed_files:
            return CommitInfo(
                sha=commit.sha,
                summary=commit.summary,
                changed_files=commit.changed_files,
                weight=base_weight,
            )
        norm_files = {p.replace("\\", "/") for p in commit.changed_files}
        overlap = len(norm_files & self.suspect_files)
        boosted = base_weight * (1.0 + 1.5 * overlap) if overlap > 0 else base_weight
        return CommitInfo(
            sha=commit.sha,
            summary=commit.summary,
            changed_files=commit.changed_files,
            weight=round(boosted, 4),
        )

    @staticmethod
    def _find_index(state: BisectState, commit_sha: str) -> int:
        for idx, commit in enumerate(state.commits):
            if commit.sha == commit_sha or commit.sha.startswith(commit_sha):
                return idx
        raise KeyError(f"Commit {commit_sha!r} not found in bisect range")
