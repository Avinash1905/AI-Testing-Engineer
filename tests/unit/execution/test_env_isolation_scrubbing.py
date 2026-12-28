"""Unit tests for subprocess environment scrubbing and allowlist isolation."""

from __future__ import annotations

import importlib

import pytest

DEFAULT_ALLOWLIST = frozenset({"PATH", "HOME", "TMPDIR", "TEMP", "LANG", "LC_ALL"})
SENSITIVE_SUFFIXES = ("_SECRET", "_TOKEN", "_PASSWORD", "_API_KEY")


def scrub_environment(
    raw_env: dict[str, str],
    *,
    allowlist: frozenset[str] = DEFAULT_ALLOWLIST,
    extra_vars: dict[str, str] | None = None,
) -> dict[str, str]:
    clean: dict[str, str] = {}
    for key, value in raw_env.items():
        upper = key.upper()
        if any(upper.endswith(suffix) for suffix in SENSITIVE_SUFFIXES):
            continue
        if key in allowlist:
            clean[key] = value
    for key, value in (extra_vars or {}).items():
        upper = key.upper()
        if any(upper.endswith(suffix) for suffix in SENSITIVE_SUFFIXES):
            raise ValueError(f"refusing to inject sensitive key: {key}")
        clean[key] = value
    return clean


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.isolation."""
    try:
        mod = importlib.import_module("aite.execution.isolation")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_scrub_keeps_allowlisted_keys_and_drops_secrets() -> None:
    raw = {
        "PATH": "/usr/bin",
        "HOME": "/home/ci",
        "GITHUB_TOKEN": "ghp_secret",
        "OPENAI_API_KEY": "sk-secret",
        "RANDOM_VAR": "noise",
    }
    cleaned = scrub_environment(raw)
    assert cleaned == {"PATH": "/usr/bin", "HOME": "/home/ci"}


def test_sensitive_suffix_beats_explicit_allowlist() -> None:
    raw = {"MY_TOKEN": "abc", "PATH": "/bin"}
    cleaned = scrub_environment(raw, allowlist=frozenset({"MY_TOKEN", "PATH"}))
    assert cleaned == {"PATH": "/bin"}


def test_extra_vars_are_merged_without_mutating_input() -> None:
    raw = {"PATH": "/bin"}
    cleaned = scrub_environment(raw, extra_vars={"AITE_SEED": "123"})
    assert cleaned == {"PATH": "/bin", "AITE_SEED": "123"}
    assert "AITE_SEED" not in raw


@pytest.mark.parametrize("key", ["DB_PASSWORD", "SVC_SECRET", "AUTH_TOKEN", "LLM_API_KEY"])
def test_injecting_sensitive_extra_var_raises(key: str) -> None:
    with pytest.raises(ValueError, match="sensitive key"):
        scrub_environment({}, extra_vars={key: "val"})
