"""Deterministic synthetic tabular and entity data generator."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Sequence

from aite.mocking.seeders import DeterministicRNG, IdSeeder

_FIRST_NAMES: tuple[str, ...] = (
    "Aarav", "Elena", "Marcus", "Sora", "Nadia", "Liam",
    "Priya", "Devon", "Yuki", "Clara", "Mateo", "Hannah",
)
_LAST_NAMES: tuple[str, ...] = (
    "Patel", "Rostova", "Chen", "Okafor", "Lindholm", "Garcia",
    "Kim", "Brooks", "Novak", "Santos", "Tanaka", "Foster",
)
_DOMAINS: tuple[str, ...] = ("example.test", "acme.test", "sandbox.local")
_COUNTRIES: tuple[str, ...] = ("US", "CA", "GB", "DE", "JP", "IN", "AU")
_CURRENCIES: tuple[str, ...] = ("USD", "EUR", "GBP", "CAD", "JPY")
_ORDER_STATUSES: tuple[str, ...] = ("pending", "paid", "shipped", "delivered", "cancelled")


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    """Declarative specification for a single generated table column."""

    name: str
    kind: str  # "int" | "float" | "str" | "bool" | "email" | "uuid" | "choice" | "date" | "custom"
    nullable_rate: float = 0.0
    min_value: float = 0.0
    max_value: float = 100.0
    choices: tuple[Any, ...] = ()
    prefix: str = "val"
    precision: int = 2
    factory: Callable[[DeterministicRNG, int], Any] | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.nullable_rate <= 1.0:
            raise ValueError("nullable_rate must be in [0.0, 1.0]")


@dataclass(frozen=True, slots=True)
class TableSchema:
    """Collection of column definitions describing a synthetic dataset."""

    name: str
    columns: tuple[ColumnSpec, ...]
    primary_key: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


class SyntheticDataGenerator:
    """Produces deterministic tabular rows and domain entities from a fixed seed."""

    def __init__(
        self,
        seed: int | str = 42,
        base_datetime: datetime | None = None,
    ) -> None:
        self._rng = DeterministicRNG(seed)
        self._ids = IdSeeder(seed)
        self._base_dt = base_datetime or datetime(2026, 1, 1, tzinfo=timezone.utc)

    def _generate_value(self, col: ColumnSpec, row_index: int) -> Any:
        if col.nullable_rate > 0.0 and self._rng.boolean(col.nullable_rate):
            return None

        kind = col.kind
        if kind == "int":
            return self._rng.randint(int(col.min_value), int(col.max_value))
        if kind == "float":
            return round(self._rng.uniform(col.min_value, col.max_value), col.precision)
        if kind == "bool":
            return self._rng.boolean(0.5)
        if kind == "uuid":
            return self._ids.uuid_str()
        if kind == "choice":
            if not col.choices:
                raise ValueError(f"Column {col.name!r} of kind 'choice' requires non-empty choices")
            return self._rng.choice(col.choices)
        if kind == "email":
            first = self._rng.choice(_FIRST_NAMES).lower()
            last = self._rng.choice(_LAST_NAMES).lower()
            domain = self._rng.choice(_DOMAINS)
            return f"{first}.{last}.{row_index}@{domain}"
        if kind == "date":
            offset_days = self._rng.randint(int(col.min_value), int(col.max_value))
            return (self._base_dt + timedelta(days=offset_days)).date().isoformat()
        if kind == "str":
            return f"{col.prefix}_{self._rng.token_alnum(8)}"
        if kind == "custom":
            if col.factory is None:
                raise ValueError(f"Column {col.name!r} of kind 'custom' requires a factory")
            return col.factory(self._rng, row_index)
        raise ValueError(f"Unsupported column kind: {kind!r}")

    def generate_rows(self, schema: TableSchema, count: int) -> list[dict[str, Any]]:
        """Generate ``count`` rows conforming to ``schema``."""
        if count < 0:
            raise ValueError("count cannot be negative")
        rows: list[dict[str, Any]] = []
        for idx in range(count):
            row: dict[str, Any] = {}
            for col in schema.columns:
                if schema.primary_key == col.name and col.kind == "int":
                    row[col.name] = idx + 1
                else:
                    row[col.name] = self._generate_value(col, idx)
            rows.append(row)
        return rows

    def generate_users(self, count: int) -> list[dict[str, Any]]:
        """Generate realistic synthetic user profile entities."""
        users: list[dict[str, Any]] = []
        for _ in range(count):
            first = self._rng.choice(_FIRST_NAMES)
            last = self._rng.choice(_LAST_NAMES)
            uid = self._ids.prefixed_id("usr")
            domain = self._rng.choice(_DOMAINS)
            created = self._base_dt + timedelta(days=self._rng.randint(0, 365))
            users.append(
                {
                    "user_id": uid,
                    "first_name": first,
                    "last_name": last,
                    "full_name": f"{first} {last}",
                    "email": f"{first.lower()}.{last.lower()}.{uid[-4:]}@{domain}",
                    "country": self._rng.choice(_COUNTRIES),
                    "is_active": self._rng.boolean(0.88),
                    "created_at": created.isoformat(),
                }
            )
        return users

    def generate_orders(
        self,
        count: int,
        user_ids: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Generate synthetic e-commerce order records optionally linked to ``user_ids``."""
        pool = list(user_ids) if user_ids else [self._ids.prefixed_id("usr") for _ in range(max(1, count // 3))]
        orders: list[dict[str, Any]] = []
        for _ in range(count):
            qty = self._rng.randint(1, 5)
            unit_price = round(self._rng.uniform(9.5, 240.0), 2)
            created = self._base_dt + timedelta(hours=self._rng.randint(0, 2400))
            orders.append(
                {
                    "order_id": self._ids.prefixed_id("ord"),
                    "user_id": self._rng.choice(pool),
                    "status": self._rng.choice(_ORDER_STATUSES),
                    "quantity": qty,
                    "unit_price": unit_price,
                    "total_amount": round(qty * unit_price, 2),
                    "currency": self._rng.choice(_CURRENCIES),
                    "created_at": created.isoformat(),
                }
            )
        return orders

    def reset(self) -> None:
        """Reset underlying RNG and ID counters for exact dataset replay."""
        self._rng.reset()
        self._ids.reset()


def to_csv_string(rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str] | None = None) -> str:
    """Serialize tabular row mappings into a UTF-8 CSV string."""
    if not rows:
        return ""
    headers = list(fieldnames) if fieldnames is not None else list(rows[0].keys())
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def to_jsonl_string(rows: Sequence[Mapping[str, Any]]) -> str:
    """Serialize row mappings into newline-delimited JSON."""
    return "\n".join(json.dumps(dict(row), sort_keys=True) for row in rows)
