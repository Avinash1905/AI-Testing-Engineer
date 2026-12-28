"""Root-cause hypothesis ranking using stack, diff, and environment signals."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Sequence

from aite.analysis.clustering import FailureCluster, tokenize_message

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "dependency_or_import",
        ("importerror", "modulenotfounderror", "cannot find module", "noclassdeffounderror"),
        "Verify installed dependency versions, exports, and runtime module paths.",
    ),
    (
        "timeout_or_network",
        ("timeout", "connectionrefused", "econnreset", "socket", "502", "503", "504"),
        "Inspect upstream latency, retry configuration, and test service readiness.",
    ),
    (
        "null_or_schema",
        ("nonetype", "attributeerror", "keyerror", "undefined", "nullpointer", "typeerror"),
        "Check recent payload schema changes, optional fields, and strict guards.",
    ),
    (
        "assertion_regression",
        ("assertionerror", "expected", "mismatch", "should equal", "assert "),
        "Compare expected outputs against recent behavioral changes in touched modules.",
    ),
    (
        "environment_or_resource",
        ("permissionerror", "memoryerror", "enospc", "filenotfounderror", "oserror"),
        "Audit filesystem permissions, temp fixtures, and runner resource limits.",
    ),
)


@dataclass(frozen=True, slots=True)
class ChangeEvent:
    """Represents a recent commit or file change candidate."""

    commit_sha: str
    author: str
    summary: str
    changed_files: tuple[str, ...]
    hours_ago: float = 0.0
    lines_changed: int = 0


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """Ranked explanation linking a failure cluster to a likely root cause."""

    rank: int
    category: str
    title: str
    confidence: float
    suspect_commit: str | None
    suspect_files: tuple[str, ...]
    evidence: tuple[str, ...]
    recommended_action: str
    signals: dict[str, float] = field(default_factory=dict)


class RootCauseRanker:
    """Scores and ranks root-cause hypotheses for a given failure cluster."""

    def __init__(self, recency_half_life_hours: float = 48.0, top_k: int = 5) -> None:
        if recency_half_life_hours <= 0:
            raise ValueError("recency_half_life_hours must be positive")
        self.recency_half_life_hours = recency_half_life_hours
        self.top_k = max(1, top_k)

    def rank(
        self,
        cluster: FailureCluster,
        changes: Sequence[ChangeEvent] = (),
        flaky_scores: dict[str, float] | None = None,
    ) -> list[Hypothesis]:
        """Produce up to `top_k` ranked hypotheses with supporting evidence."""
        candidates: list[Hypothesis] = []
        frame_files = self._extract_frame_files(cluster)
        exc_category, exc_action = self._classify_exception(cluster)

        for event in changes:
            hypothesis = self._score_change(cluster, event, frame_files, exc_category, exc_action)
            if hypothesis is not None:
                candidates.append(hypothesis)

        flaky_hint = self._score_flakiness(cluster, flaky_scores or {})
        if flaky_hint is not None:
            candidates.append(flaky_hint)

        candidates.append(self._fallback_hypothesis(cluster, frame_files, exc_category, exc_action))
        candidates.sort(key=lambda h: (-h.confidence, h.category, h.title))

        ranked: list[Hypothesis] = []
        for idx, item in enumerate(candidates[: self.top_k], start=1):
            ranked.append(
                Hypothesis(
                    rank=idx,
                    category=item.category,
                    title=item.title,
                    confidence=round(min(0.99, max(0.05, item.confidence)), 4),
                    suspect_commit=item.suspect_commit,
                    suspect_files=item.suspect_files,
                    evidence=item.evidence,
                    recommended_action=item.recommended_action,
                    signals=item.signals,
                )
            )
        return ranked

    def _extract_frame_files(self, cluster: FailureCluster) -> set[str]:
        files: set[str] = set()
        for member in cluster.members:
            for frame in member.trace.app_frames or member.trace.frames:
                files.add(frame.normalized_path())
        return files

    def _classify_exception(self, cluster: FailureCluster) -> tuple[str, str]:
        haystack = " ".join(
            [
                cluster.common_exception.lower(),
                cluster.representative.trace.normalized_message.lower(),
                " ".join(cluster.top_terms),
            ]
        )
        for category, needles, action in _CATEGORY_RULES:
            if any(needle in haystack for needle in needles):
                return category, action
        return "unknown_regression", "Inspect the innermost application frame and recent diff."

    def _score_change(
        self,
        cluster: FailureCluster,
        event: ChangeEvent,
        frame_files: set[str],
        exc_category: str,
        exc_action: str,
    ) -> Hypothesis | None:
        norm_changed = {path.replace("\\", "/") for path in event.changed_files}
        exact_overlap = sorted(norm_changed & frame_files)
        basename_frame = {path.rsplit("/", 1)[-1]: path for path in frame_files}
        fuzzy_overlap = [
            path
            for path in sorted(norm_changed)
            if path not in exact_overlap and path.rsplit("/", 1)[-1] in basename_frame
        ]
        overlap_files = exact_overlap or fuzzy_overlap

        file_signal = 0.0
        if exact_overlap:
            file_signal = min(1.0, 0.55 + 0.15 * len(exact_overlap))
        elif fuzzy_overlap:
            file_signal = min(0.65, 0.35 + 0.1 * len(fuzzy_overlap))

        recency_signal = math.exp(
            -max(0.0, event.hours_ago) * math.log(2) / self.recency_half_life_hours
        )
        churn_signal = min(1.0, math.log1p(max(0, event.lines_changed)) / math.log1p(500))

        summary_tokens = set(tokenize_message(event.summary))
        cluster_tokens = set(cluster.top_terms)
        lexical_signal = (
            len(summary_tokens & cluster_tokens) / len(cluster_tokens)
            if cluster_tokens
            else 0.0
        )

        confidence = (
            0.50 * file_signal
            + 0.25 * recency_signal
            + 0.15 * lexical_signal
            + 0.10 * churn_signal
        )
        if confidence < 0.18 and not overlap_files:
            return None

        evidence = [f"Commit {event.commit_sha[:8]} ({event.hours_ago:.1f}h ago): {event.summary}"]
        if exact_overlap:
            evidence.append(f"Directly modifies stack frame file(s): {', '.join(exact_overlap)}")
        elif fuzzy_overlap:
            evidence.append(f"Modifies matching basename file(s): {', '.join(fuzzy_overlap)}")
        if lexical_signal > 0:
            shared = sorted(summary_tokens & cluster_tokens)
            evidence.append(f"Commit summary overlaps error terms: {', '.join(shared)}")

        return Hypothesis(
            rank=0,
            category=exc_category,
            title=f"Recent change {event.commit_sha[:8]} introduced {cluster.common_exception}",
            confidence=confidence,
            suspect_commit=event.commit_sha,
            suspect_files=tuple(overlap_files or sorted(norm_changed)[:3]),
            evidence=tuple(evidence),
            recommended_action=exc_action,
            signals={
                "file_overlap": round(file_signal, 4),
                "recency": round(recency_signal, 4),
                "lexical": round(lexical_signal, 4),
                "churn": round(churn_signal, 4),
            },
        )

    def _score_flakiness(
        self,
        cluster: FailureCluster,
        flaky_scores: dict[str, float],
    ) -> Hypothesis | None:
        matched = [flaky_scores[tid] for tid in cluster.affected_tests if tid in flaky_scores]
        if not matched:
            return None
        avg_flake = sum(matched) / len(matched)
        if avg_flake < 0.35:
            return None
        return Hypothesis(
            rank=0,
            category="test_flakiness",
            title="Intermittent test flakiness likely explains cluster",
            confidence=min(0.92, avg_flake * 0.9),
            suspect_commit=None,
            suspect_files=tuple(sorted(self._extract_frame_files(cluster))[:3]),
            evidence=(
                f"Historical flakiness mean score is {avg_flake:.2f} across {len(matched)} test(s).",
            ),
            recommended_action="Quarantine or stabilize timing, shared state, and external mocks.",
            signals={"flakiness": round(avg_flake, 4)},
        )

    def _fallback_hypothesis(
        self,
        cluster: FailureCluster,
        frame_files: set[str],
        exc_category: str,
        exc_action: str,
    ) -> Hypothesis:
        evidence = [
            f"Observed {cluster.common_exception} across {cluster.size} failure(s).",
        ]
        if cluster.common_frame:
            evidence.append(f"Most frequent frame: {cluster.common_frame}")
        return Hypothesis(
            rank=0,
            category=exc_category,
            title=f"Unattributed {cluster.common_exception} ({exc_category.replace('_', ' ')})",
            confidence=0.25 if frame_files else 0.15,
            suspect_commit=None,
            suspect_files=tuple(sorted(frame_files)[:3]),
            evidence=tuple(evidence),
            recommended_action=exc_action,
            signals={"cluster_size": float(cluster.size)},
        )
