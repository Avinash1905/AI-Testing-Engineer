"""Similarity-based clustering for grouping related test failures."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
import re
from typing import Iterable, Sequence

from aite.analysis.stacktrace import ParsedStackTrace, StackTraceParser

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "not", "are", "was", "were", "has"}
)


@dataclass(frozen=True, slots=True)
class FailureRecord:
    """Input failure record to be grouped by similarity."""

    test_id: str
    trace: ParsedStackTrace
    suite: str = ""
    tags: tuple[str, ...] = ()
    metadata: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_raw(
        cls,
        test_id: str,
        raw_traceback: str,
        parser: StackTraceParser | None = None,
        suite: str = "",
        tags: Sequence[str] = (),
    ) -> FailureRecord:
        """Build a record directly from raw traceback text."""
        active_parser = parser or StackTraceParser()
        return cls(
            test_id=test_id,
            trace=active_parser.parse(raw_traceback),
            suite=suite,
            tags=tuple(tags),
        )


@dataclass(frozen=True, slots=True)
class FailureCluster:
    """A cluster of failures sharing a common signature or high similarity."""

    cluster_id: str
    representative: FailureRecord
    members: tuple[FailureRecord, ...]
    mean_similarity: float
    common_exception: str
    common_frame: str | None
    top_terms: tuple[str, ...]

    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def affected_tests(self) -> tuple[str, ...]:
        return tuple(member.test_id for member in self.members)


def tokenize_message(text: str) -> list[str]:
    """Extract normalized alphanumeric tokens from an error message."""
    tokens = _TOKEN_RE.findall(text.lower())
    return [tok for tok in tokens if len(tok) > 1 and tok not in _STOPWORDS]


def jaccard_similarity(left: set[str], right: set[str]) -> float:
    """Compute Jaccard similarity between two sets, returning 1.0 if both empty."""
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def cosine_similarity(left: Counter[str], right: Counter[str]) -> float:
    """Compute cosine similarity between two token frequency vectors."""
    if not left or not right:
        return 0.0
    shared = set(left) & set(right)
    numerator = sum(left[k] * right[k] for k in shared)
    left_norm = math.sqrt(sum(v * v for v in left.values()))
    right_norm = math.sqrt(sum(v * v for v in right.values()))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return numerator / (left_norm * right_norm)


def frame_similarity(left: ParsedStackTrace, right: ParsedStackTrace) -> float:
    """Compute similarity between the top application frames of two traces."""
    left_keys = {f.canonical_key() for f in (left.app_frames or left.frames)}
    right_keys = {f.canonical_key() for f in (right.app_frames or right.frames)}
    if not left_keys and not right_keys:
        return 0.5
    base = jaccard_similarity(left_keys, right_keys)
    left_top = left.top_app_frame
    right_top = right.top_app_frame
    if left_top and right_top and left_top.canonical_key() == right_top.canonical_key():
        return min(1.0, base * 0.65 + 0.35)
    return base


class FailureClusterer:
    """Groups failures via exact-signature bucketing followed by centroid merging."""

    def __init__(
        self,
        threshold: float = 0.55,
        exc_weight: float = 0.25,
        message_weight: float = 0.35,
        frame_weight: float = 0.40,
    ) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError("threshold must be in (0.0, 1.0]")
        total = exc_weight + message_weight + frame_weight
        if total <= 0.0:
            raise ValueError("similarity weights must sum to a positive value")
        self.threshold = threshold
        self.exc_weight = exc_weight / total
        self.message_weight = message_weight / total
        self.frame_weight = frame_weight / total

    def similarity(self, left: FailureRecord, right: FailureRecord) -> float:
        """Compute weighted similarity score in [0.0, 1.0] between two failures."""
        if left.trace.signature and left.trace.signature == right.trace.signature:
            return 1.0
        exc_score = 1.0 if left.trace.exception_type == right.trace.exception_type else 0.0
        left_tokens = Counter(tokenize_message(left.trace.normalized_message or left.trace.message))
        right_tokens = Counter(
            tokenize_message(right.trace.normalized_message or right.trace.message)
        )
        msg_score = cosine_similarity(left_tokens, right_tokens)
        frm_score = frame_similarity(left.trace, right.trace)
        return (
            self.exc_weight * exc_score
            + self.message_weight * msg_score
            + self.frame_weight * frm_score
        )

    def cluster(self, records: Iterable[FailureRecord]) -> list[FailureCluster]:
        """Cluster records greedily around highest-degree centroids, sorted by size."""
        items = list(records)
        if not items:
            return []

        buckets: list[list[FailureRecord]] = []
        for record in items:
            best_idx = -1
            best_score = -1.0
            for idx, bucket in enumerate(buckets):
                score = self._bucket_score(record, bucket)
                if score > best_score:
                    best_score = score
                    best_idx = idx
            if best_idx >= 0 and best_score >= self.threshold:
                buckets[best_idx].append(record)
            else:
                buckets.append([record])

        merged = self._merge_close_buckets(buckets)
        clusters = [self._build_cluster(idx, members) for idx, members in enumerate(merged, start=1)]
        clusters.sort(key=lambda c: (-c.size, c.cluster_id))
        return clusters

    def _bucket_score(self, record: FailureRecord, bucket: Sequence[FailureRecord]) -> float:
        scores = [self.similarity(record, existing) for existing in bucket]
        return sum(scores) / len(scores)

    def _merge_close_buckets(self, buckets: list[list[FailureRecord]]) -> list[list[FailureRecord]]:
        changed = True
        while changed and len(buckets) > 1:
            changed = False
            for i in range(len(buckets)):
                for j in range(i + 1, len(buckets)):
                    pair_score = self._pair_mean(buckets[i], buckets[j])
                    if pair_score >= self.threshold:
                        buckets[i].extend(buckets[j])
                        del buckets[j]
                        changed = True
                        break
                if changed:
                    break
        return buckets

    def _pair_mean(self, left: Sequence[FailureRecord], right: Sequence[FailureRecord]) -> float:
        total = 0.0
        count = 0
        for a in left:
            for b in right:
                total += self.similarity(a, b)
                count += 1
        return total / count if count else 0.0

    def _build_cluster(self, index: int, members: Sequence[FailureRecord]) -> FailureCluster:
        rep = self._pick_representative(members)
        mean_sim = self._mean_internal_similarity(members)
        exc_counts = Counter(m.trace.exception_type for m in members)
        common_exc = exc_counts.most_common(1)[0][0]
        frame_counts = Counter(
            m.trace.top_app_frame.canonical_key()
            for m in members
            if m.trace.top_app_frame is not None
        )
        common_frame = frame_counts.most_common(1)[0][0] if frame_counts else None
        term_counts: Counter[str] = Counter()
        for member in members:
            term_counts.update(
                tokenize_message(member.trace.normalized_message or member.trace.message)
            )
        top_terms = tuple(term for term, _ in term_counts.most_common(5))
        return FailureCluster(
            cluster_id=f"CL-{index:03d}",
            representative=rep,
            members=tuple(members),
            mean_similarity=round(mean_sim, 4),
            common_exception=common_exc,
            common_frame=common_frame,
            top_terms=top_terms,
        )

    def _pick_representative(self, members: Sequence[FailureRecord]) -> FailureRecord:
        if len(members) == 1:
            return members[0]
        return max(
            members,
            key=lambda m: (
                sum(self.similarity(m, other) for other in members if other is not m),
                len(m.trace.app_frames),
            ),
        )

    def _mean_internal_similarity(self, members: Sequence[FailureRecord]) -> float:
        if len(members) <= 1:
            return 1.0
        total = 0.0
        pairs = 0
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                total += self.similarity(members[i], members[j])
                pairs += 1
        return total / pairs if pairs else 1.0
