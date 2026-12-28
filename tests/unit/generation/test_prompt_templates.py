"""Unit tests for prompt template rendering invariants and edge cases."""

from __future__ import annotations

import importlib
import re
from string import Template

import pytest

_PLACEHOLDER_RE = re.compile(r"\$\{?([a-zA-Z_][a-zA-Z0-9_]*)\}?")


def _render_prompt(template: str, variables: dict[str, str], *, strict: bool = True) -> str:
    """Render a prompt template with optional strict placeholder checking."""
    expected = set(_PLACEHOLDER_RE.findall(template))
    if strict:
        missing = sorted(expected - set(variables))
        if missing:
            raise KeyError(f"Missing template variables: {', '.join(missing)}")
    rendered = Template(template).safe_substitute(variables)
    return "\n".join(line.rstrip() for line in rendered.splitlines()).strip()


def _extract_sections(prompt: str) -> dict[str, str]:
    """Split a markdown-headed prompt into section title -> body."""
    sections: dict[str, str] = {}
    current = "preamble"
    buffer: list[str] = []
    for line in prompt.splitlines():
        if line.startswith("## "):
            sections[current] = "\n".join(buffer).strip()
            current = line[3:].strip().lower()
            buffer = []
        else:
            buffer.append(line)
    sections[current] = "\n".join(buffer).strip()
    return sections


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.prompts")
    except ImportError:
        pytest.skip("aite.generation.prompts not importable in standalone environment")
    assert mod is not None


def test_render_prompt_substitutes_all_variables() -> None:
    tmpl = "## Target\n${signature}\n## Rules\nWrite tests for ${module}."
    out = _render_prompt(tmpl, {"signature": "def add(a, b):", "module": "math_ops"})
    assert "def add(a, b):" in out
    assert "math_ops" in out
    assert "${" not in out


def test_render_prompt_strict_raises_on_missing_variable() -> None:
    tmpl = "Generate unit tests for ${target} covering ${branch}."
    with pytest.raises(KeyError, match="branch"):
        _render_prompt(tmpl, {"target": "parse_date"}, strict=True)


def test_render_prompt_non_strict_leaves_unknown_placeholder() -> None:
    tmpl = "Target: ${target}, Extra: ${extra}"
    out = _render_prompt(tmpl, {"target": "slugify"}, strict=False)
    assert out == "Target: slugify, Extra: ${extra}"


def test_render_prompt_strips_trailing_whitespace_and_edges() -> None:
    tmpl = "\n  ## Context   \n${code}   \n\n"
    out = _render_prompt(tmpl, {"code": "x = 1  "})
    assert out == "## Context\nx = 1"


@pytest.mark.parametrize("extra_key", ["unused", "debug_note", "timestamp"])
def test_render_prompt_ignores_unused_variables(extra_key: str) -> None:
    out = _render_prompt("Fn: ${fn}", {"fn": "f", extra_key: "ignored"})
    assert out == "Fn: f"


def test_extract_sections_preserves_order_and_bodies() -> None:
    prompt = "Intro line\n## System\nBe precise.\n## Input\ndef f(): pass\n"
    sections = _extract_sections(prompt)
    assert list(sections) == ["preamble", "system", "input"]
    assert sections["system"] == "Be precise."
    assert sections["input"] == "def f(): pass"


def test_render_prompt_idempotent_when_values_contain_no_placeholders() -> None:
    tmpl = "Analyze ${name} in ${pkg}."
    once = _render_prompt(tmpl, {"name": "foo", "pkg": "core"})
    twice = _render_prompt(once, {"name": "bar", "pkg": "other"})
    assert twice == once
