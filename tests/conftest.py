"""Shared pytest fixtures for the `aite` test suite."""

from __future__ import annotations

from pathlib import Path
from typing import List

import pytest


@pytest.fixture()
def sample_repo(tmp_path: Path) -> Path:
    """Create a minimal Python repository fixture for discovery/scan tests."""
    src_dir = tmp_path / "src" / "demo_pkg"
    src_dir.mkdir(parents=True)
    (src_dir / "__init__.py").write_text('"""Demo package."""\n', encoding="utf-8")
    (src_dir / "calculator.py").write_text(
        (
            "class Calculator:\n"
            "    def add(self, a: int, b: int) -> int:\n"
            "        return a + b\n\n"
            "    def divide(self, a: float, b: float) -> float:\n"
            "        if b == 0:\n"
            "            raise ValueError('division by zero')\n"
            "        return a / b\n"
        ),
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_calculator.py").write_text(
        "def test_add_smoke():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture()
def sample_snippets() -> List[str]:
    """Valid Python test snippets for evaluation metric tests."""
    return [
        "def test_positive():\n    assert 2 + 2 == 4\n    assert 4 > 0\n",
        "def test_edge():\n    assert '' == ''\n",
    ]
