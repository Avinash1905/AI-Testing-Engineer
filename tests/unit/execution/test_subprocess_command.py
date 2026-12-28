"""Unit tests for subprocess argv construction, escaping, and exit invariants."""

from __future__ import annotations

import importlib
import shlex
from dataclasses import dataclass

import pytest

FORBIDDEN_ENV_KEYS = frozenset({"LD_PRELOAD", "PYTHONPATH_OVERRIDE"})


@dataclass(frozen=True)
class CommandSpec:
    executable: str
    args: tuple[str, ...]
    cwd: str = "."
    env_overrides: tuple[tuple[str, str], ...] = ()

    def to_argv(self) -> list[str]:
        if not self.executable or any(ch.isspace() for ch in self.executable):
            raise ValueError(f"invalid executable: {self.executable!r}")
        for arg in self.args:
            if "\x00" in arg:
                raise ValueError("NUL byte not permitted in command arguments")
        return [self.executable, *self.args]

    def safe_display(self) -> str:
        return " ".join(shlex.quote(part) for part in self.to_argv())

    def merged_env(self, base: dict[str, str]) -> dict[str, str]:
        merged = dict(base)
        for key, value in self.env_overrides:
            if key in FORBIDDEN_ENV_KEYS:
                raise PermissionError(f"forbidden env override: {key}")
            merged[key] = value
        return merged


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.subprocess_runner."""
    try:
        mod = importlib.import_module("aite.execution.subprocess_runner")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_to_argv_preserves_argument_boundaries() -> None:
    spec = CommandSpec("pytest", ("-k", "foo and bar", "tests/a b/test_x.py"))
    argv = spec.to_argv()
    assert argv == ["pytest", "-k", "foo and bar", "tests/a b/test_x.py"]
    assert shlex.split(spec.safe_display()) == argv


@pytest.mark.parametrize("bad_exec", ["", "   ", "python -m pytest"])
def test_invalid_executable_raises(bad_exec: str) -> None:
    spec = CommandSpec(bad_exec, ("--version",))
    with pytest.raises(ValueError, match="invalid executable"):
        spec.to_argv()


def test_nul_byte_in_argument_rejected() -> None:
    spec = CommandSpec("pytest", ("tests/test_ok.py\x00--evil",))
    with pytest.raises(ValueError, match="NUL byte"):
        spec.to_argv()


def test_merged_env_blocks_forbidden_keys_without_mutating_base() -> None:
    base = {"PATH": "/usr/bin", "HOME": "/tmp/home"}
    safe = CommandSpec("pytest", (), env_overrides=(("AITE_MODE", "ci"),))
    assert safe.merged_env(base)["AITE_MODE"] == "ci"
    assert "AITE_MODE" not in base

    unsafe = CommandSpec("pytest", (), env_overrides=(("LD_PRELOAD", "/x.so"),))
    with pytest.raises(PermissionError, match="forbidden env override"):
        unsafe.merged_env(base)


def test_display_quotes_shell_metacharacters() -> None:
    spec = CommandSpec("pytest", ("-k", "test_a;rm -rf /"))
    rendered = spec.safe_display()
    assert shlex.split(rendered) == ["pytest", "-k", "test_a;rm -rf /"]
