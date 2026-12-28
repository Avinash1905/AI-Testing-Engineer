"""Path safety, glob matching, file traversal, and validation utilities."""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any, TypeVar
from urllib.parse import urlparse

from aite.core.exceptions import PathSecurityError, ValidationError

T = TypeVar("T")

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_posix_path(path: str | Path) -> str:
    """Convert any OS path into a normalized forward-slash relative string."""
    text = str(path).replace("\\", "/")
    normalized = PurePosixPath(text).as_posix()
    return normalized[2:] if normalized.startswith("./") else normalized


def resolve_within_root(root: Path, candidate: str | Path) -> Path:
    """Resolve ``candidate`` under ``root`` and reject directory traversal escapes."""
    resolved_root = Path(root).resolve()
    raw = Path(candidate)
    resolved = raw.resolve() if raw.is_absolute() else (resolved_root / raw).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise PathSecurityError(
            f"Path {candidate!r} escapes workspace root {resolved_root}",
            context={"root": str(resolved_root), "candidate": str(candidate)},
            cause=exc,
        ) from exc
    return resolved


def relative_posix(root: Path, path: Path) -> str:
    """Return a repository-relative POSIX path string from ``root`` to ``path``."""
    return normalize_posix_path(resolve_within_root(root, path).relative_to(Path(root).resolve()))


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    norm = normalize_posix_path(pattern)
    parts: list[str] = []
    idx = 0
    length = len(norm)
    while idx < length:
        if norm[idx : idx + 3] == "**/":
            parts.append("(?:.*/)?")
            idx += 3
        elif norm[idx : idx + 2] == "**":
            parts.append(".*")
            idx += 2
        elif norm[idx] == "*":
            parts.append("[^/]*")
            idx += 1
        elif norm[idx] == "?":
            parts.append("[^/]")
            idx += 1
        else:
            parts.append(re.escape(norm[idx]))
            idx += 1
    return re.compile("^" + "".join(parts) + "$")


def matches_glob(path: str | Path, pattern: str) -> bool:
    """Return True if POSIX-normalized ``path`` matches glob ``pattern``."""
    norm_path = normalize_posix_path(path)
    if "**" in pattern:
        return bool(_glob_to_regex(pattern).match(norm_path))
    return fnmatch.fnmatchcase(norm_path, normalize_posix_path(pattern))


def matches_any_glob(path: str | Path, patterns: Iterable[str]) -> bool:
    """Return True if ``path`` matches at least one glob pattern."""
    return any(matches_glob(path, pattern) for pattern in patterns)


def filter_paths(
    paths: Iterable[str | Path],
    *,
    include: Sequence[str] = (),
    exclude: Sequence[str] = (),
) -> list[str]:
    """Filter paths by optional include globs and exclude globs."""
    result: list[str] = []
    for raw in paths:
        norm = normalize_posix_path(raw)
        if include and not matches_any_glob(norm, include):
            continue
        if exclude and matches_any_glob(norm, exclude):
            continue
        result.append(norm)
    return result


def iter_source_files(
    root: Path,
    *,
    include_globs: Sequence[str] = (),
    exclude_globs: Sequence[str] = (),
    extensions: Iterable[str] | None = None,
    max_file_size_bytes: int | None = None,
    include_hidden: bool = False,
    follow_symlinks: bool = False,
) -> Iterator[Path]:
    """Yield sorted repository files matching include, exclude, and size constraints."""
    resolved_root = Path(root).resolve()
    allowed_exts = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions} if extensions else None

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=follow_symlinks):
        current = Path(dirpath)
        rel_dir = "" if current == resolved_root else normalize_posix_path(current.relative_to(resolved_root))

        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            if not include_hidden and dname.startswith("."):
                continue
            rel_sub = f"{rel_dir}/{dname}" if rel_dir else dname
            if exclude_globs and matches_any_glob(f"{rel_sub}/", exclude_globs):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if not include_hidden and fname.startswith("."):
                continue
            rel_file = f"{rel_dir}/{fname}" if rel_dir else fname
            if include_globs and not matches_any_glob(rel_file, include_globs):
                continue
            if exclude_globs and matches_any_glob(rel_file, exclude_globs):
                continue
            full_path = current / fname
            if allowed_exts is not None and full_path.suffix.lower() not in allowed_exts:
                continue
            if max_file_size_bytes is not None:
                try:
                    if full_path.stat().st_size > max_file_size_bytes:
                        continue
                except OSError:
                    continue
            yield full_path


def safe_read_text(path: Path, *, max_bytes: int = 2_097_152) -> str | None:
    """Read UTF-8 text safely, returning ``None`` for binary or oversized files."""
    target = Path(path)
    try:
        if target.stat().st_size > max_bytes:
            return None
        raw = target.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    return raw.decode("utf-8", errors="replace")


def slugify(text: str, *, max_length: int = 64) -> str:
    """Convert arbitrary text into a lowercase hyphen-separated slug."""
    lowered = _SLUG_NON_ALNUM_RE.sub("-", text.strip().lower()).strip("-")
    if max_length > 0:
        lowered = lowered[:max_length].rstrip("-")
    return lowered or "item"


def ensure_non_empty(value: str, field_name: str) -> str:
    """Validate that a string is non-empty after stripping whitespace."""
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{field_name} must not be empty", context={"field": field_name})
    return cleaned


def validate_identifier(name: str, *, field_name: str = "identifier") -> str:
    """Validate that ``name`` is a valid ASCII programming identifier."""
    if not _IDENTIFIER_RE.match(name):
        raise ValidationError(
            f"Invalid {field_name}: {name!r}",
            context={"field": field_name, "value": name},
        )
    return name


def validate_url(url: str, *, allowed_schemes: Iterable[str] = ("http", "https")) -> str:
    """Validate that ``url`` has a scheme in ``allowed_schemes`` and a network location."""
    parsed = urlparse(url.strip())
    schemes = {s.lower() for s in allowed_schemes}
    if parsed.scheme.lower() not in schemes or not parsed.netloc:
        raise ValidationError(
            f"Invalid URL: {url!r}",
            context={"url": url, "allowed_schemes": sorted(schemes)},
        )
    return url.strip()


def clamp(value: float, minimum: float, maximum: float) -> float:
    """Clamp ``value`` into the closed interval ``[minimum, maximum]``."""
    return max(minimum, min(maximum, value))


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge two mappings without mutating either input."""
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def chunked(items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    """Yield contiguous chunks of length at most ``size``."""
    if size < 1:
        raise ValueError(f"Chunk size must be >= 1, got {size}")
    for start in range(0, len(items), size):
        yield items[start : start + size]


def truncate_text(text: str, max_chars: int, *, suffix: str = "...") -> str:
    """Truncate ``text`` cleanly to ``max_chars`` characters."""
    if len(text) <= max_chars:
        return text
    if max_chars <= len(suffix):
        return suffix[:max_chars]
    return text[: max_chars - len(suffix)] + suffix


__all__ = [
    "chunked",
    "clamp",
    "deep_merge",
    "ensure_non_empty",
    "filter_paths",
    "iter_source_files",
    "matches_any_glob",
    "matches_glob",
    "normalize_posix_path",
    "relative_posix",
    "resolve_within_root",
    "safe_read_text",
    "slugify",
    "truncate_text",
    "validate_identifier",
    "validate_url",
]
