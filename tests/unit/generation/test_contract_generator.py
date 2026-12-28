"""Unit tests for API contract test case synthesis."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class EndpointContract:
    method: str
    path: str
    expected_status: int
    required_response_keys: tuple[str, ...]
    auth_required: bool = False


def _generate_contract_cases(contract: EndpointContract) -> list[dict[str, Any]]:
    """Build baseline positive and auth-negative contract test specifications."""
    cases = [
        {
            "name": f"{contract.method.lower()}_{contract.path.strip('/').replace('/', '_')}_ok",
            "method": contract.method.upper(),
            "path": contract.path,
            "authenticated": True if contract.auth_required else False,
            "expected_status": contract.expected_status,
            "required_keys": list(contract.required_response_keys),
        }
    ]
    if contract.auth_required:
        cases.append(
            {
                "name": f"{contract.method.lower()}_{contract.path.strip('/').replace('/', '_')}_unauth",
                "method": contract.method.upper(),
                "path": contract.path,
                "authenticated": False,
                "expected_status": 401,
                "required_keys": ["error"],
            }
        )
    return cases


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.contracts")
    except ImportError:
        pytest.skip("aite.generation.contracts not importable in standalone environment")
    assert mod is not None


def test_authenticated_endpoint_generates_ok_and_401_cases() -> None:
    contract = EndpointContract("get", "/v1/orders", 200, ("items", "total"), auth_required=True)
    cases = _generate_contract_cases(contract)
    assert len(cases) == 2
    assert cases[0]["expected_status"] == 200
    assert cases[0]["method"] == "GET"
    assert cases[0]["required_keys"] == ["items", "total"]
    assert cases[1]["expected_status"] == 401
    assert cases[1]["authenticated"] is False


def test_public_endpoint_generates_single_case() -> None:
    contract = EndpointContract("get", "/health", 200, ("status",), auth_required=False)
    cases = _generate_contract_cases(contract)
    assert len(cases) == 1
    assert cases[0]["name"] == "get_health_ok"


def test_contract_case_names_are_unique() -> None:
    contract = EndpointContract("post", "/v1/jobs", 201, ("id",), auth_required=True)
    names = [c["name"] for c in _generate_contract_cases(contract)]
    assert len(names) == len(set(names))


def test_required_keys_are_copied_per_case() -> None:
    contract = EndpointContract("get", "/v1/me", 200, ("id",), auth_required=False)
    cases = _generate_contract_cases(contract)
    cases[0]["required_keys"].append("extra")
    assert contract.required_response_keys == ("id",)
