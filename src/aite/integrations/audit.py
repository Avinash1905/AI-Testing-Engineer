"""Tamper-evident SHA-256 hash-chained audit ledger for test events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Any

GENESIS_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Single immutable record in the hash-chained audit ledger."""

    seq: int
    timestamp: str
    event_type: str
    actor: str
    payload: dict[str, Any]
    prev_hash: str
    entry_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "actor": self.actor,
            "payload": self.payload,
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuditEntry:
        return cls(
            seq=int(data["seq"]),
            timestamp=str(data["timestamp"]),
            event_type=str(data["event_type"]),
            actor=str(data["actor"]),
            payload=dict(data.get("payload", {})),
            prev_hash=str(data["prev_hash"]),
            entry_hash=str(data["entry_hash"]),
        )


@dataclass(frozen=True, slots=True)
class AuditVerificationResult:
    """Integrity verification outcome across an entire audit ledger."""

    valid: bool
    entries_checked: int
    broken_at_seq: int | None = None
    reason: str = ""


def _compute_entry_hash(
    seq: int,
    timestamp: str,
    event_type: str,
    actor: str,
    payload: dict[str, Any],
    prev_hash: str,
) -> str:
    canonical = json.dumps(
        {
            "seq": seq,
            "timestamp": timestamp,
            "event_type": event_type,
            "actor": actor,
            "payload": payload,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLedger:
    """Append-only hash-chained ledger supporting JSONL export/import and verification."""

    def __init__(self, entries: list[AuditEntry] | None = None) -> None:
        self._entries: list[AuditEntry] = list(entries) if entries else []

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    @property
    def head_hash(self) -> str:
        """Return the hash of the most recent record, or the genesis hash if empty."""
        return self._entries[-1].entry_hash if self._entries else GENESIS_HASH

    def append(
        self,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        timestamp: str | None = None,
    ) -> AuditEntry:
        """Append a new signed record linked to the current chain head."""
        seq = len(self._entries) + 1
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        prev_hash = self.head_hash
        safe_payload = dict(payload)
        entry_hash = _compute_entry_hash(
            seq=seq,
            timestamp=ts,
            event_type=event_type,
            actor=actor,
            payload=safe_payload,
            prev_hash=prev_hash,
        )
        entry = AuditEntry(
            seq=seq,
            timestamp=ts,
            event_type=event_type,
            actor=actor,
            payload=safe_payload,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        self._entries.append(entry)
        return entry

    def verify(self) -> AuditVerificationResult:
        """Recompute every hash link and sequence number to detect tampering."""
        expected_prev = GENESIS_HASH
        for expected_seq, entry in enumerate(self._entries, start=1):
            if entry.seq != expected_seq:
                return AuditVerificationResult(
                    valid=False,
                    entries_checked=expected_seq,
                    broken_at_seq=entry.seq,
                    reason=f"Sequence mismatch: expected {expected_seq}, got {entry.seq}.",
                )
            if entry.prev_hash != expected_prev:
                return AuditVerificationResult(
                    valid=False,
                    entries_checked=expected_seq,
                    broken_at_seq=entry.seq,
                    reason="Previous hash link does not match preceding entry.",
                )
            recomputed = _compute_entry_hash(
                seq=entry.seq,
                timestamp=entry.timestamp,
                event_type=entry.event_type,
                actor=entry.actor,
                payload=entry.payload,
                prev_hash=entry.prev_hash,
            )
            if entry.entry_hash != recomputed:
                return AuditVerificationResult(
                    valid=False,
                    entries_checked=expected_seq,
                    broken_at_seq=entry.seq,
                    reason="Entry hash mismatch; payload or metadata was modified.",
                )
            expected_prev = entry.entry_hash

        return AuditVerificationResult(
            valid=True,
            entries_checked=len(self._entries),
            reason="All ledger entries verified.",
        )

    def filter_by_event(self, event_type: str) -> list[AuditEntry]:
        """Return all entries matching `event_type` in chronological order."""
        return [entry for entry in self._entries if entry.event_type == event_type]

    def filter_by_actor(self, actor: str) -> list[AuditEntry]:
        """Return all entries produced by `actor` in chronological order."""
        return [entry for entry in self._entries if entry.actor == actor]

    def to_jsonl(self) -> str:
        """Serialize the entire ledger as newline-delimited JSON."""
        return "\n".join(
            json.dumps(entry.to_dict(), sort_keys=True, ensure_ascii=True)
            for entry in self._entries
        ) + ("\n" if self._entries else "")

    @classmethod
    def from_jsonl(cls, text: str) -> AuditLedger:
        """Deserialize a ledger from newline-delimited JSON."""
        entries: list[AuditEntry] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            entries.append(AuditEntry.from_dict(json.loads(stripped)))
        return cls(entries=entries)

    def snapshot_digest(self) -> str:
        """Return a concise digest summarizing ledger length and head hash."""
        return f"{len(self._entries)}:{self.head_hash[:16]}"
