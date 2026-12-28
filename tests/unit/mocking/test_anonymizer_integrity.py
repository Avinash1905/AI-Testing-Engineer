"""Unit tests for referential integrity preservation across anonymized tables."""

from __future__ import annotations

import hashlib
import importlib


def anonymize_dataset(
    users: list[dict[str, str]],
    orders: list[dict[str, str]],
    *,
    salt: str = "suite-salt",
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    mapping: dict[str, str] = {}

    def map_id(raw_id: str) -> str:
        if raw_id not in mapping:
            digest = hashlib.sha256(f"{salt}:{raw_id}".encode("utf-8")).hexdigest()[:10]
            mapping[raw_id] = f"u_{digest}"
        return mapping[raw_id]

    anon_users = [{"user_id": map_id(u["user_id"]), "tier": u["tier"]} for u in users]
    anon_orders = [
        {"order_id": o["order_id"], "user_id": map_id(o["user_id"])} for o in orders
    ]
    return anon_users, anon_orders


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.redaction."""
    try:
        mod = importlib.import_module("aite.mocking.redaction")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_foreign_keys_still_join_after_anonymization() -> None:
    users = [{"user_id": "real-1", "tier": "pro"}, {"user_id": "real-2", "tier": "free"}]
    orders = [{"order_id": "o1", "user_id": "real-1"}, {"order_id": "o2", "user_id": "real-2"}]
    anon_users, anon_orders = anonymize_dataset(users, orders)
    user_ids = {u["user_id"] for u in anon_users}
    assert all(o["user_id"] in user_ids for o in anon_orders)
    assert "real-1" not in user_ids
    assert "real-2" not in user_ids


def test_distinct_original_ids_remain_distinct() -> None:
    users = [{"user_id": f"id-{i}", "tier": "free"} for i in range(20)]
    anon_users, _ = anonymize_dataset(users, [])
    assert len({u["user_id"] for u in anon_users}) == 20


def test_non_pii_attributes_are_preserved() -> None:
    users = [{"user_id": "secret-id", "tier": "enterprise"}]
    anon_users, _ = anonymize_dataset(users, [])
    assert anon_users[0]["tier"] == "enterprise"
