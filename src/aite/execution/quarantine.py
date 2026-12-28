"""Quarantine ledger for isolating flaky tests with auto-unquarantine rules."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Iterable, Sequence

from aite.execution.base import ExecutionStatus, TestCaseSpec, TestResult


@dataclass(frozen=True, slots=True)
class QuarantinePolicy:
    """Rules governing automatic release and expiration of quarantined tests."""

    passes_to_unquarantine: int = 10
    max_quarantine_days: float = 14.0
    auto_release_on_expiry: bool = False

    def __post_init__(self) -> None:
        if self.passes_to_unquarantine < 1:
            raise ValueError("passes_to_unquarantine must be >= 1")
        if self.max_quarantine_days <= 0:
            raise ValueError("max_quarantine_days must be positive")


@dataclass(frozen=True, slots=True)
class QuarantineEntry:
    """Persistent record describing a currently quarantined test."""

    node_id: str
    reason: str
    quarantined_at: float
    owner: str = "unassigned"
    ticket: str | None = None
    consecutive_passes: int = 0
    total_passes: int = 0
    total_failures: int = 0
    tags: tuple[str, ...] = field(default_factory=tuple)

    def age_days(self, now: float | None = None) -> float:
        """Return elapsed quarantine duration in days."""
        current = time.time() if now is None else now
        return max(0.0, (current - self.quarantined_at) / 86_400.0)

    def to_dict(self) -> dict[str, object]:
        return {
            "node_id": self.node_id,
            "reason": self.reason,
            "quarantined_at": self.quarantined_at,
            "owner": self.owner,
            "ticket": self.ticket,
            "consecutive_passes": self.consecutive_passes,
            "total_passes": self.total_passes,
            "total_failures": self.total_failures,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> QuarantineEntry:
        return cls(
            node_id=str(data["node_id"]),
            reason=str(data.get("reason", "")),
            quarantined_at=float(data["quarantined_at"]),  # type: ignore[arg-type]
            owner=str(data.get("owner", "unassigned")),
            ticket=str(data["ticket"]) if data.get("ticket") is not None else None,
            consecutive_passes=int(data.get("consecutive_passes", 0)),  # type: ignore[arg-type]
            total_passes=int(data.get("total_passes", 0)),  # type: ignore[arg-type]
            total_failures=int(data.get("total_failures", 0)),  # type: ignore[arg-type]
            tags=tuple(str(t) for t in data.get("tags", ())),  # type: ignore[union-attr]
        )


@dataclass(frozen=True, slots=True)
class QuarantineTransition:
    """Audit event emitted when a test enters or leaves quarantine."""

    node_id: str
    action: str  # "quarantined" | "unquarantined" | "expired"
    reason: str
    timestamp: float


class QuarantineLedger:
    """Tracks quarantined tests, partitions suites, and evaluates recovery."""

    def __init__(
        self,
        policy: QuarantinePolicy | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._policy = policy or QuarantinePolicy()
        self._clock = clock or time.time
        self._entries: dict[str, QuarantineEntry] = {}
        self._audit: list[QuarantineTransition] = []

    @property
    def policy(self) -> QuarantinePolicy:
        return self._policy

    @property
    def audit_log(self) -> tuple[QuarantineTransition, ...]:
        return tuple(self._audit)

    def _now(self) -> float:
        return float(self._clock())

    def quarantine(
        self,
        node_id: str,
        reason: str,
        owner: str = "unassigned",
        ticket: str | None = None,
        tags: Sequence[str] = (),
    ) -> QuarantineEntry:
        """Add or update a test in the quarantine ledger."""
        now = self._now()
        entry = QuarantineEntry(
            node_id=node_id,
            reason=reason,
            quarantined_at=now,
            owner=owner,
            ticket=ticket,
            tags=tuple(tags),
        )
        self._entries[node_id] = entry
        self._audit.append(
            QuarantineTransition(
                node_id=node_id,
                action="quarantined",
                reason=reason,
                timestamp=now,
            )
        )
        return entry

    def unquarantine(self, node_id: str, reason: str = "manual_release") -> QuarantineEntry | None:
        """Remove a test from quarantine and record the audit transition."""
        removed = self._entries.pop(node_id, None)
        if removed is not None:
            self._audit.append(
                QuarantineTransition(
                    node_id=node_id,
                    action="unquarantined",
                    reason=reason,
                    timestamp=self._now(),
                )
            )
        return removed

    def is_quarantined(self, node_id: str) -> bool:
        return node_id in self._entries

    def get(self, node_id: str) -> QuarantineEntry | None:
        return self._entries.get(node_id)

    def entries(self) -> list[QuarantineEntry]:
        """Return all active entries sorted by node ID."""
        return [self._entries[k] for k in sorted(self._entries)]

    def partition(
        self,
        specs: Iterable[TestCaseSpec],
    ) -> tuple[list[TestCaseSpec], list[TestCaseSpec]]:
        """Split test specs into ``(active_specs, quarantined_specs)``."""
        active: list[TestCaseSpec] = []
        quarantined: list[TestCaseSpec] = []
        for spec in specs:
            if spec.node_id in self._entries:
                quarantined.append(spec)
            else:
                active.append(spec)
        return active, quarantined

    def record_result(self, result: TestResult) -> QuarantineTransition | None:
        """Update recovery counters for a quarantined test result.

        Returns a :class:`QuarantineTransition` if the test was automatically
        unquarantined by reaching ``passes_to_unquarantine``.
        """
        entry = self._entries.get(result.node_id)
        if entry is None or result.status == ExecutionStatus.SKIPPED:
            return None

        if result.passed:
            updated = replace(
                entry,
                consecutive_passes=entry.consecutive_passes + 1,
                total_passes=entry.total_passes + 1,
            )
            self._entries[entry.node_id] = updated
            if updated.consecutive_passes >= self._policy.passes_to_unquarantine:
                self._entries.pop(entry.node_id)
                transition = QuarantineTransition(
                    node_id=entry.node_id,
                    action="unquarantined",
                    reason=f"auto_recovered_after_{updated.consecutive_passes}_passes",
                    timestamp=self._now(),
                )
                self._audit.append(transition)
                return transition
            return None

        self._entries[entry.node_id] = replace(
            entry,
            consecutive_passes=0,
            total_failures=entry.total_failures + 1,
        )
        return None

    def find_expired(self) -> list[QuarantineEntry]:
        """Return entries whose age exceeds ``policy.max_quarantine_days``."""
        now = self._now()
        return [
            entry
            for entry in self.entries()
            if entry.age_days(now) >= self._policy.max_quarantine_days
        ]

    def process_expiries(self) -> list[QuarantineTransition]:
        """Emit expiry audit events and optionally release expired entries."""
        transitions: list[QuarantineTransition] = []
        now = self._now()
        for entry in self.find_expired():
            if self._policy.auto_release_on_expiry:
                self._entries.pop(entry.node_id, None)
                action = "unquarantined"
                reason = f"expired_after_{entry.age_days(now):.1f}_days"
            else:
                action = "expired"
                reason = f"overdue_review_{entry.age_days(now):.1f}_days"
            transition = QuarantineTransition(
                node_id=entry.node_id,
                action=action,
                reason=reason,
                timestamp=now,
            )
            self._audit.append(transition)
            transitions.append(transition)
        return transitions

    def save(self, path: Path) -> None:
        """Persist ledger entries and audit history as JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "entries": [entry.to_dict() for entry in self.entries()],
            "audit": [
                {
                    "node_id": t.node_id,
                    "action": t.action,
                    "reason": t.reason,
                    "timestamp": t.timestamp,
                }
                for t in self._audit
            ],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path, policy: QuarantinePolicy | None = None) -> QuarantineLedger:
        """Load a ledger from JSON; return empty ledger if the file is missing."""
        ledger = cls(policy=policy)
        if not path.exists():
            return ledger
        raw = json.loads(path.read_text(encoding="utf-8"))
        for item in raw.get("entries", []):
            entry = QuarantineEntry.from_dict(item)
            ledger._entries[entry.node_id] = entry
        for item in raw.get("audit", []):
            ledger._audit.append(
                QuarantineTransition(
                    node_id=str(item["node_id"]),
                    action=str(item["action"]),
                    reason=str(item["reason"]),
                    timestamp=float(item["timestamp"]),
                )
            )
        return ledger
