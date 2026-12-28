"""Typed settings and environment configuration loader for ``aite``."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Final

ENV_PREFIX: Final[str] = "AITE_"
DEFAULT_EXCLUDE_GLOBS: Final[tuple[str, ...]] = (
    ".git/**",
    ".venv/**",
    "venv/**",
    "node_modules/**",
    "dist/**",
    "build/**",
    "__pycache__/**",
    "*.egg-info/**",
)


class LogLevel(str, Enum):
    """Supported logging verbosity levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class ExecutionMode(str, Enum):
    """Operating mode controlling safety checks and reporting behavior."""

    LOCAL = "local"
    CI = "ci"
    DRY_RUN = "dry_run"


def _parse_bool(raw: str, key: str) -> bool:
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value for {key}: {raw!r}")


def _parse_int(raw: str, key: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer value for {key}: {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{key} must be <= {maximum}, got {value}")
    return value


def _parse_float(raw: str, key: str, *, minimum: float | None = None) -> float:
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid float value for {key}: {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _parse_tuple(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True, slots=True)
class DiscoverySettings:
    """Configuration for source code discovery and indexing."""

    max_file_size_bytes: int = 1_048_576
    include_hidden: bool = False
    follow_symlinks: bool = False
    exclude_globs: tuple[str, ...] = DEFAULT_EXCLUDE_GLOBS
    languages: tuple[str, ...] = ("python", "javascript", "typescript", "java", "go")

    def validate(self) -> None:
        if self.max_file_size_bytes <= 0:
            raise ValueError("discovery.max_file_size_bytes must be positive")
        if not self.languages:
            raise ValueError("discovery.languages must contain at least one language")


@dataclass(frozen=True, slots=True)
class RunnerSettings:
    """Configuration for test execution workers and timeouts."""

    workers: int = 4
    timeout_seconds: float = 120.0
    fail_fast: bool = False
    max_retries: int = 1
    env_passthrough: tuple[str, ...] = ("PATH", "HOME", "LANG", "LC_ALL")

    def validate(self) -> None:
        if self.workers < 1:
            raise ValueError("runner.workers must be >= 1")
        if self.timeout_seconds <= 0:
            raise ValueError("runner.timeout_seconds must be > 0")
        if self.max_retries < 0:
            raise ValueError("runner.max_retries must be >= 0")


@dataclass(frozen=True, slots=True)
class CacheSettings:
    """Configuration for content-addressed and LRU/TTL caching."""

    enabled: bool = True
    directory: Path = Path(".aite/cache")
    max_entries: int = 4096
    ttl_seconds: float = 3600.0

    def validate(self) -> None:
        if self.max_entries < 1:
            raise ValueError("cache.max_entries must be >= 1")
        if self.ttl_seconds <= 0:
            raise ValueError("cache.ttl_seconds must be > 0")


@dataclass(frozen=True, slots=True)
class TelemetrySettings:
    """Configuration for structured logging, metrics, and tracing."""

    enabled: bool = True
    log_level: LogLevel = LogLevel.INFO
    json_logs: bool = False
    service_name: str = "aite"
    export_path: Path | None = None

    def validate(self) -> None:
        if not self.service_name.strip():
            raise ValueError("telemetry.service_name must not be empty")


@dataclass(frozen=True, slots=True)
class AiteSettings:
    """Top-level immutable settings container for an ``aite`` session."""

    workspace_root: Path = field(default_factory=Path.cwd)
    mode: ExecutionMode = ExecutionMode.LOCAL
    discovery: DiscoverySettings = field(default_factory=DiscoverySettings)
    runner: RunnerSettings = field(default_factory=RunnerSettings)
    cache: CacheSettings = field(default_factory=CacheSettings)
    telemetry: TelemetrySettings = field(default_factory=TelemetrySettings)
    extra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "workspace_root", Path(self.workspace_root).resolve())
        object.__setattr__(self, "extra", dict(self.extra))
        self.validate()

    def validate(self) -> None:
        """Validate all configuration sections, raising ``ValueError`` on issues."""
        self.discovery.validate()
        self.runner.validate()
        self.cache.validate()
        self.telemetry.validate()

    def to_dict(self) -> dict[str, Any]:
        """Serialize settings into a JSON-compatible dictionary."""
        raw = asdict(self)
        raw["workspace_root"] = str(self.workspace_root)
        raw["mode"] = self.mode.value
        raw["cache"]["directory"] = str(self.cache.directory)
        raw["telemetry"]["log_level"] = self.telemetry.log_level.value
        raw["telemetry"]["export_path"] = (
            str(self.telemetry.export_path) if self.telemetry.export_path else None
        )
        raw["discovery"]["exclude_globs"] = list(self.discovery.exclude_globs)
        raw["discovery"]["languages"] = list(self.discovery.languages)
        raw["runner"]["env_passthrough"] = list(self.runner.env_passthrough)
        return raw


class SettingsLoader:
    """Load and merge ``AiteSettings`` from JSON files and environment variables."""

    def __init__(self, prefix: str = ENV_PREFIX) -> None:
        self._prefix = prefix

    def load(
        self,
        *,
        config_path: Path | None = None,
        environ: Mapping[str, str] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> AiteSettings:
        """Compose settings with precedence: defaults < file < env < overrides."""
        data: dict[str, Any] = {}
        if config_path is not None:
            data = self._read_json_file(config_path)

        env = environ if environ is not None else os.environ
        self._apply_env(data, env)

        if overrides:
            self._merge_dict(data, overrides)

        return self._build_settings(data)

    def _read_json_file(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError(f"Configuration file not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Configuration root must be a JSON object: {path}")
        return payload

    def _apply_env(self, target: dict[str, Any], env: Mapping[str, str]) -> None:
        def get(suffix: str) -> str | None:
            return env.get(f"{self._prefix}{suffix}")

        if (val := get("WORKSPACE_ROOT")) is not None:
            target["workspace_root"] = val
        if (val := get("MODE")) is not None:
            target["mode"] = val

        discovery = target.setdefault("discovery", {})
        if (val := get("DISCOVERY_MAX_FILE_SIZE")) is not None:
            discovery["max_file_size_bytes"] = _parse_int(val, "AITE_DISCOVERY_MAX_FILE_SIZE", minimum=1)
        if (val := get("DISCOVERY_INCLUDE_HIDDEN")) is not None:
            discovery["include_hidden"] = _parse_bool(val, "AITE_DISCOVERY_INCLUDE_HIDDEN")
        if (val := get("DISCOVERY_EXCLUDE_GLOBS")) is not None:
            discovery["exclude_globs"] = _parse_tuple(val)
        if (val := get("DISCOVERY_LANGUAGES")) is not None:
            discovery["languages"] = _parse_tuple(val)

        runner = target.setdefault("runner", {})
        if (val := get("RUNNER_WORKERS")) is not None:
            runner["workers"] = _parse_int(val, "AITE_RUNNER_WORKERS", minimum=1)
        if (val := get("RUNNER_TIMEOUT")) is not None:
            runner["timeout_seconds"] = _parse_float(val, "AITE_RUNNER_TIMEOUT", minimum=0.001)
        if (val := get("RUNNER_FAIL_FAST")) is not None:
            runner["fail_fast"] = _parse_bool(val, "AITE_RUNNER_FAIL_FAST")
        if (val := get("RUNNER_MAX_RETRIES")) is not None:
            runner["max_retries"] = _parse_int(val, "AITE_RUNNER_MAX_RETRIES", minimum=0)

        cache = target.setdefault("cache", {})
        if (val := get("CACHE_ENABLED")) is not None:
            cache["enabled"] = _parse_bool(val, "AITE_CACHE_ENABLED")
        if (val := get("CACHE_DIR")) is not None:
            cache["directory"] = val
        if (val := get("CACHE_MAX_ENTRIES")) is not None:
            cache["max_entries"] = _parse_int(val, "AITE_CACHE_MAX_ENTRIES", minimum=1)
        if (val := get("CACHE_TTL")) is not None:
            cache["ttl_seconds"] = _parse_float(val, "AITE_CACHE_TTL", minimum=0.001)

        telemetry = target.setdefault("telemetry", {})
        if (val := get("TELEMETRY_ENABLED")) is not None:
            telemetry["enabled"] = _parse_bool(val, "AITE_TELEMETRY_ENABLED")
        if (val := get("LOG_LEVEL")) is not None:
            telemetry["log_level"] = val.strip().upper()
        if (val := get("JSON_LOGS")) is not None:
            telemetry["json_logs"] = _parse_bool(val, "AITE_JSON_LOGS")
        if (val := get("SERVICE_NAME")) is not None:
            telemetry["service_name"] = val.strip()
        if (val := get("TELEMETRY_EXPORT_PATH")) is not None:
            telemetry["export_path"] = val.strip() or None

    def _merge_dict(self, base: dict[str, Any], update: Mapping[str, Any]) -> None:
        for key, value in update.items():
            if isinstance(value, Mapping) and isinstance(base.get(key), dict):
                self._merge_dict(base[key], value)
            else:
                base[key] = value

    def _build_settings(self, data: dict[str, Any]) -> AiteSettings:
        disc_raw = dict(data.get("discovery", {}))
        if "exclude_globs" in disc_raw:
            disc_raw["exclude_globs"] = tuple(disc_raw["exclude_globs"])
        if "languages" in disc_raw:
            disc_raw["languages"] = tuple(disc_raw["languages"])

        run_raw = dict(data.get("runner", {}))
        if "env_passthrough" in run_raw:
            run_raw["env_passthrough"] = tuple(run_raw["env_passthrough"])

        cache_raw = dict(data.get("cache", {}))
        if "directory" in cache_raw:
            cache_raw["directory"] = Path(cache_raw["directory"])

        tel_raw = dict(data.get("telemetry", {}))
        if "log_level" in tel_raw:
            tel_raw["log_level"] = LogLevel(str(tel_raw["log_level"]).upper())
        if tel_raw.get("export_path"):
            tel_raw["export_path"] = Path(tel_raw["export_path"])

        mode = ExecutionMode(str(data.get("mode", ExecutionMode.LOCAL.value)).lower())
        workspace_root = Path(data.get("workspace_root", Path.cwd()))

        return AiteSettings(
            workspace_root=workspace_root,
            mode=mode,
            discovery=DiscoverySettings(**disc_raw),
            runner=RunnerSettings(**run_raw),
            cache=CacheSettings(**cache_raw),
            telemetry=TelemetrySettings(**tel_raw),
            extra=data.get("extra", {}),
        )


def load_settings(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> AiteSettings:
    """Convenience wrapper around :class:`SettingsLoader`."""
    return SettingsLoader().load(
        config_path=config_path,
        environ=environ,
        overrides=overrides,
    )


__all__ = [
    "DEFAULT_EXCLUDE_GLOBS",
    "ENV_PREFIX",
    "AiteSettings",
    "CacheSettings",
    "DiscoverySettings",
    "ExecutionMode",
    "LogLevel",
    "RunnerSettings",
    "SettingsLoader",
    "TelemetrySettings",
    "load_settings",
]
