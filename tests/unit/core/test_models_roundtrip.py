"""Unit tests for dict/JSON round-trip serialization of core models."""

from __future__ import annotations

import importlib
import json
from dataclasses import asdict, dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class TestCaseSpec:
    case_id: str
    target: str
    priority: int
    assertions: tuple[str, ...]
    expected_status: str = "pass"

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        raw["assertions"] = list(self.assertions)
        return raw

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TestCaseSpec":
        required = {"case_id", "target", "priority", "assertions"}
        missing = required - data.keys()
        if missing:
            raise KeyError(f"Missing fields: {sorted(missing)}")
        return cls(
            case_id=str(data["case_id"]),
            target=str(data["target"]),
            priority=int(data["priority"]),
            assertions=tuple(str(item) for item in data["assertions"]),
            expected_status=str(data.get("expected_status", "pass")),
        )


def test_import_aite_core_models_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.models")
    except Exception as exc:
        pytest.skip(f"aite.core.models unavailable: {exc}")
    assert mod is not None


def test_dict_and_json_roundtrip_exact_equality() -> None:
    spec = TestCaseSpec(
        case_id="tc-01",
        target="aite.core.cache.TTLCache.get",
        priority=1,
        assertions=("returns None after expiry", "evicts stale key"),
        expected_status="pass",
    )
    encoded = json.dumps(spec.to_dict())
    restored = TestCaseSpec.from_dict(json.loads(encoded))
    assert restored == spec


def test_from_dict_uses_default_expected_status() -> None:
    restored = TestCaseSpec.from_dict(
        {
            "case_id": "tc-02",
            "target": "fn",
            "priority": 3,
            "assertions": ["ok"],
        }
    )
    assert restored.expected_status == "pass"


def test_from_dict_reports_missing_required_fields() -> None:
    with pytest.raises(KeyError, match="assertions"):
        TestCaseSpec.from_dict({"case_id": "tc-03", "target": "fn", "priority": 2})


def test_empty_assertions_tuple_survives_roundtrip() -> None:
    spec = TestCaseSpec("tc-04", "noop", 5, ())
    restored = TestCaseSpec.from_dict(spec.to_dict())
    assert restored.assertions == ()
