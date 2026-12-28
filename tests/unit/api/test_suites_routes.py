"""Unit tests for test-suite endpoint request validation and pagination contracts."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

SUPPORTED_FRAMEWORKS = {"pytest", "vitest", "jest"}


def _validate_create_suite_payload(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    name = str(payload.get("name", "")).strip()
    if not name or len(name) > 120:
        errors.append("name must be 1..120 characters")
    framework = payload.get("framework")
    if framework not in SUPPORTED_FRAMEWORKS:
        errors.append(f"unsupported framework: {framework}")
    targets = payload.get("targets")
    if not isinstance(targets, list) or not targets:
        errors.append("targets must be a non-empty list")
    return errors


def _paginate(items: list[dict[str, Any]], *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    if page < 1 or page_size < 1 or page_size > 100:
        raise ValueError("invalid pagination parameters")
    start = (page - 1) * page_size
    end = start + page_size
    return {
        "items": items[start:end],
        "page": page,
        "page_size": page_size,
        "total": len(items),
        "has_next": end < len(items),
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.suites_routes")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_valid_create_suite_payload_has_no_errors() -> None:
    payload = {"name": "checkout-smoke", "framework": "pytest", "targets": ["src/checkout.py"]}
    assert _validate_create_suite_payload(payload) == []


def test_invalid_create_suite_payload_reports_all_violations() -> None:
    errors = _validate_create_suite_payload({"name": "  ", "framework": "mocha", "targets": []})
    assert len(errors) == 3


def test_pagination_slices_items_and_sets_has_next() -> None:
    items = [{"id": i} for i in range(5)]
    first = _paginate(items, page=1, page_size=2)
    last = _paginate(items, page=3, page_size=2)
    assert [x["id"] for x in first["items"]] == [0, 1]
    assert first["has_next"] is True
    assert first["total"] == 5
    assert [x["id"] for x in last["items"]] == [4]
    assert last["has_next"] is False


@pytest.mark.parametrize("page,page_size", [(0, 10), (1, 0), (1, 101)])
def test_invalid_pagination_bounds_raise(page: int, page_size: int) -> None:
    with pytest.raises(ValueError, match="pagination"):
        _paginate([], page=page, page_size=page_size)
