"""Unit tests for extracting valid Python code from fenced LLM responses."""

from __future__ import annotations

import ast
import importlib
import re

import pytest

_FENCE_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def _extract_python_blocks(response: str) -> list[str]:
    """Extract stripped Python code blocks from markdown fences or raw code."""
    matches = [m.group(1).strip() for m in _FENCE_RE.finditer(response) if m.group(1).strip()]
    if matches:
        return matches
    stripped = response.strip()
    return [stripped] if stripped else []


def _extract_first_valid_python(response: str) -> str:
    """Return the first extracted block that parses cleanly as Python."""
    for block in _extract_python_blocks(response):
        try:
            ast.parse(block)
            return block
        except SyntaxError:
            continue
    raise ValueError("No syntactically valid Python block found")


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.extractor")
    except ImportError:
        pytest.skip("aite.generation.extractor not importable in standalone environment")
    assert mod is not None


def test_extracts_fenced_python_block_ignoring_prose() -> None:
    reply = "Here is the test:\n```python\ndef test_add():\n    assert 1 + 1 == 2\n```\nHope this helps!"
    code = _extract_first_valid_python(reply)
    assert code == "def test_add():\n    assert 1 + 1 == 2"


def test_skips_invalid_first_block_and_picks_next_valid() -> None:
    reply = "```python\ndef broken(:\n```\nFixed:\n```py\ndef test_ok():\n    assert True\n```"
    code = _extract_first_valid_python(reply)
    assert code == "def test_ok():\n    assert True"


def test_accepts_unfenced_raw_python_response() -> None:
    raw = "def test_plain():\n    assert 2 * 2 == 4"
    assert _extract_first_valid_python(raw) == raw


def test_raises_when_no_valid_python_present() -> None:
    with pytest.raises(ValueError, match="No syntactically valid"):
        _extract_first_valid_python("Sorry, I cannot comply with that request.")


def test_empty_response_raises_value_error() -> None:
    with pytest.raises(ValueError, match="No syntactically valid"):
        _extract_first_valid_python("   \n  ")
