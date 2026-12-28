"""Isolated subprocess test runner with sanitized environments and output caps."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from aite.execution.base import ExecutionStatus, TestCaseSpec, TestResult

DEFAULT_ALLOWED_ENV_KEYS: frozenset[str] = frozenset(
    {
        "PATH",
        "PATHEXT",
        "HOME",
        "USERPROFILE",
        "TEMP",
        "TMP",
        "TMPDIR",
        "SYSTEMROOT",
        "WINDIR",
        "LANG",
        "LC_ALL",
        "PYTHONPATH",
        "VIRTUAL_ENV",
    }
)


@dataclass(frozen=True, slots=True)
class SubprocessConfig:
    """Configuration governing subprocess isolation and safety limits."""

    base_command: tuple[str, ...] = (sys.executable, "-m", "pytest")
    cwd: Path | None = None
    allowed_env_keys: frozenset[str] = DEFAULT_ALLOWED_ENV_KEYS
    extra_env: Mapping[str, str] = field(default_factory=dict)
    isolate_workdir: bool = False
    max_output_chars: int = 65_536
    grace_period_seconds: float = 2.0
    encoding: str = "utf-8"

    def __post_init__(self) -> None:
        if self.max_output_chars < 128:
            raise ValueError("max_output_chars must be at least 128")
        if self.grace_period_seconds < 0:
            raise ValueError("grace_period_seconds cannot be negative")


def sanitize_env(
    source_env: Mapping[str, str],
    allowed_keys: frozenset[str] = DEFAULT_ALLOWED_ENV_KEYS,
    extra_env: Mapping[str, str] | None = None,
    spec_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build a minimal deterministic environment for a subprocess run.

    Only keys explicitly listed in ``allowed_keys`` (case-insensitive on
    Windows) are copied from ``source_env`` before applying ``extra_env`` and
    per-test ``spec_env`` overrides.
    """
    allowed_upper = {k.upper() for k in allowed_keys}
    sanitized: dict[str, str] = {}
    for key, value in source_env.items():
        if key in allowed_keys or (os.name == "nt" and key.upper() in allowed_upper):
            sanitized[key] = value
    if extra_env:
        sanitized.update(extra_env)
    if spec_env:
        sanitized.update(spec_env)
    sanitized.setdefault("PYTHONUNBUFFERED", "1")
    sanitized.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return sanitized


def _truncate_output(text: str, max_chars: int) -> str:
    """Keep both head and tail when subprocess output exceeds ``max_chars``."""
    if len(text) <= max_chars:
        return text
    marker = f"\n... [truncated {len(text) - max_chars} chars] ...\n"
    remaining = max(0, max_chars - len(marker))
    head = remaining // 2
    tail = remaining - head
    return f"{text[:head]}{marker}{text[-tail:] if tail else ''}"


def _terminate_process(proc: subprocess.Popen[str], grace_period: float) -> tuple[str, str]:
    """Terminate a process (and group on POSIX), escalating to kill if needed."""
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        else:
            proc.terminate()
    except OSError:
        pass

    try:
        stdout, stderr = proc.communicate(timeout=max(0.05, grace_period))
        return stdout or "", stderr or ""
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except OSError:
            pass
        stdout, stderr = proc.communicate()
        return stdout or "", stderr or ""


class SubprocessTestRunner:
    """Runs each :class:`TestCaseSpec` inside an isolated child process."""

    def __init__(self, config: SubprocessConfig | None = None) -> None:
        self._config = config or SubprocessConfig()

    @property
    def config(self) -> SubprocessConfig:
        """Return the immutable runner configuration."""
        return self._config

    def build_command(self, spec: TestCaseSpec) -> list[str]:
        """Resolve the argv sequence for ``spec``."""
        if spec.command:
            return list(spec.command)
        return [*self._config.base_command, spec.node_id]

    def _classify_exit_code(self, exit_code: int) -> ExecutionStatus:
        if exit_code == 0:
            return ExecutionStatus.PASSED
        if exit_code == 5:
            # pytest exit code 5 means no tests collected.
            return ExecutionStatus.SKIPPED
        if exit_code in {1}:
            return ExecutionStatus.FAILED
        return ExecutionStatus.ERROR

    def _execute_in_dir(
        self,
        spec: TestCaseSpec,
        argv: Sequence[str],
        workdir: Path | None,
    ) -> TestResult:
        env = sanitize_env(
            source_env=os.environ,
            allowed_keys=self._config.allowed_env_keys,
            extra_env=self._config.extra_env,
            spec_env=spec.env,
        )
        popen_kwargs: dict[str, object] = {
            "cwd": str(workdir) if workdir is not None else None,
            "env": env,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": self._config.encoding,
            "errors": "replace",
        }
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

        start = time.perf_counter()
        try:
            proc = subprocess.Popen(list(argv), **popen_kwargs)  # type: ignore[arg-type]
        except OSError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.ERROR,
                duration_ms=elapsed_ms,
                error_message=f"Failed to spawn subprocess: {exc}",
            )

        try:
            stdout, stderr = proc.communicate(timeout=spec.timeout_seconds)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            status = self._classify_exit_code(proc.returncode)
            return TestResult(
                node_id=spec.node_id,
                status=status,
                duration_ms=elapsed_ms,
                stdout=_truncate_output(stdout or "", self._config.max_output_chars),
                stderr=_truncate_output(stderr or "", self._config.max_output_chars),
                exit_code=proc.returncode,
                error_message=None if status == ExecutionStatus.PASSED else f"Exit code {proc.returncode}",
            )
        except subprocess.TimeoutExpired:
            stdout, stderr = _terminate_process(proc, self._config.grace_period_seconds)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.TIMEOUT,
                duration_ms=elapsed_ms,
                stdout=_truncate_output(stdout, self._config.max_output_chars),
                stderr=_truncate_output(stderr, self._config.max_output_chars),
                exit_code=proc.returncode,
                error_message=f"Timed out after {spec.timeout_seconds:.2f}s",
            )

    def run_test(self, spec: TestCaseSpec) -> TestResult:
        """Execute ``spec`` in a dedicated subprocess and capture its outcome."""
        argv = self.build_command(spec)
        if self._config.isolate_workdir:
            with tempfile.TemporaryDirectory(prefix="aite_run_") as tmp_dir:
                return self._execute_in_dir(spec, argv, Path(tmp_dir))
        return self._execute_in_dir(spec, argv, self._config.cwd)
