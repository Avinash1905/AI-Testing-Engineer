"""AI-Testing-Engineer (``aite``) package root.

Provides zero-dependency Python 3.10+ building blocks for repository
discovery, static analysis, risk ranking, test planning, and reporting.
"""

from __future__ import annotations

from importlib import metadata as _metadata
from typing import Final

APP_NAME: Final[str] = "aite"
APP_DISPLAY_NAME: Final[str] = "AI-Testing-Engineer"
DEFAULT_VERSION: Final[str] = "0.1.0"


def get_version() -> str:
    """Return the installed package version, falling back to ``DEFAULT_VERSION``."""
    try:
        return _metadata.version(APP_NAME)
    except _metadata.PackageNotFoundError:
        return DEFAULT_VERSION


__version__: Final[str] = get_version()

__all__ = [
    "APP_DISPLAY_NAME",
    "APP_NAME",
    "DEFAULT_VERSION",
    "__version__",
    "get_version",
]
