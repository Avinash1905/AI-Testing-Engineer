"""PII detection, deterministic pseudonymization, and dataset anonymization."""

from __future__ import annotations

import hashlib
import hmac
import re
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Pattern, Sequence

PII_PATTERNS: dict[str, Pattern[str]] = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}(?!\d)"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card": re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    "ipv4": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}


class MaskStrategy(str, Enum):
    """Transformation strategy applied to sensitive dataset fields."""

    REDACT = "redact"
    HASH = "hash"
    PARTIAL_MASK = "partial_mask"
    SYNTHETIC_EMAIL = "synthetic_email"
    DROP = "drop"


@dataclass(frozen=True, slots=True)
class PIIFinding:
    """Single detected PII match inside a text value or table field."""

    field_name: str
    pii_type: str
    match_count: int


@dataclass(frozen=True, slots=True)
class AnonymizationConfig:
    """Configuration controlling field-level masking and deterministic hashing."""

    salt: str = "aite-default-salt"
    field_strategies: Mapping[str, MaskStrategy] = field(default_factory=dict)
    default_strategy: MaskStrategy = MaskStrategy.PARTIAL_MASK
    auto_detect: bool = True
    redact_token: str = "[REDACTED]"
    hash_length: int = 12
    email_domain: str = "anon.example.test"


def detect_pii_types(value: str) -> list[tuple[str, int]]:
    """Return ``(pii_type, match_count)`` pairs found in ``value``."""
    findings: list[tuple[str, int]] = []
    for pii_type, pattern in PII_PATTERNS.items():
        matches = pattern.findall(value)
        if matches:
            findings.append((pii_type, len(matches)))
    return findings


def detect_pii(records: Sequence[Mapping[str, Any]]) -> list[PIIFinding]:
    """Scan a collection of row mappings and aggregate detected PII counts by field."""
    counts: Counter[tuple[str, str]] = Counter()
    for row in records:
        for field_name, value in row.items():
            if not isinstance(value, str):
                continue
            for pii_type, hit_count in detect_pii_types(value):
                counts[(field_name, pii_type)] += hit_count
    return [
        PIIFinding(field_name=fname, pii_type=ptype, match_count=total)
        for (fname, ptype), total in sorted(counts.items())
    ]


class DatasetAnonymizer:
    """Deterministically masks or pseudonymizes PII fields while preserving referential integrity."""

    def __init__(self, config: AnonymizationConfig | None = None) -> None:
        self._config = config or AnonymizationConfig()
        self._salt_bytes = self._config.salt.encode("utf-8")

    def _hmac_token(self, value: str) -> str:
        digest = hmac.new(self._salt_bytes, value.encode("utf-8"), hashlib.sha256).hexdigest()
        return digest[: self._config.hash_length]

    def _partial_mask(self, value: str) -> str:
        if "@" in value and PII_PATTERNS["email"].fullmatch(value.strip()):
            local, domain = value.split("@", 1)
            visible = local[:1]
            return f"{visible}***@{domain}"
        digits = re.sub(r"\D", "", value)
        if len(digits) >= 4:
            return f"{'*' * (len(digits) - 4)}{digits[-4:]}"
        if len(value) <= 2:
            return "*" * len(value)
        return f"{value[0]}{'*' * (len(value) - 2)}{value[-1]}"

    def mask_value(self, value: str, strategy: MaskStrategy) -> str:
        """Apply ``strategy`` to a single string value."""
        if strategy == MaskStrategy.REDACT:
            return self._config.redact_token
        if strategy == MaskStrategy.HASH:
            return f"anon_{self._hmac_token(value)}"
        if strategy == MaskStrategy.SYNTHETIC_EMAIL:
            return f"user_{self._hmac_token(value)}@{self._config.email_domain}"
        if strategy == MaskStrategy.PARTIAL_MASK:
            return self._partial_mask(value)
        return value

    def _scrub_inline_pii(self, text: str) -> str:
        scrubbed = text
        for pii_type, pattern in PII_PATTERNS.items():
            if pii_type == "email":
                scrubbed = pattern.sub(
                    lambda m: self.mask_value(m.group(0), MaskStrategy.SYNTHETIC_EMAIL),
                    scrubbed,
                )
            elif pii_type in {"ssn", "credit_card"}:
                scrubbed = pattern.sub(self._config.redact_token, scrubbed)
            elif pii_type in {"phone", "ipv4"}:
                scrubbed = pattern.sub(
                    lambda m: self.mask_value(m.group(0), MaskStrategy.HASH),
                    scrubbed,
                )
        return scrubbed

    def anonymize_record(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """Anonymize a single dictionary record according to policy."""
        output: dict[str, Any] = {}
        for key, value in record.items():
            strategy = self._config.field_strategies.get(key)
            if strategy == MaskStrategy.DROP:
                continue
            if value is None:
                output[key] = None
                continue
            if strategy is not None:
                output[key] = self.mask_value(str(value), strategy)
                continue
            if self._config.auto_detect and isinstance(value, str):
                if detect_pii_types(value):
                    output[key] = self._scrub_inline_pii(value)
                else:
                    output[key] = value
            else:
                output[key] = value
        return output

    def anonymize_dataset(self, records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Anonymize every record in ``records`` while preserving row order."""
        return [self.anonymize_record(row) for row in records]


def check_k_anonymity(
    records: Sequence[Mapping[str, Any]],
    quasi_identifiers: Sequence[str],
    k: int = 2,
) -> tuple[bool, int]:
    """Check whether ``records`` satisfy k-anonymity over ``quasi_identifiers``.

    Returns ``(is_compliant, min_group_size)``.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    if not records or not quasi_identifiers:
        return True, len(records)
    groups: Counter[tuple[Any, ...]] = Counter(
        tuple(row.get(col) for col in quasi_identifiers) for row in records
    )
    min_group = min(groups.values())
    return min_group >= k, min_group
