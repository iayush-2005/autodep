from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path
from typing import Iterable


DEFAULT_IGNORE_PATTERNS = (
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".eggs",
    "*.egg-info",
    "build",
    "dist",
    "site-packages",
    ".venv",
    "venv",
    "env",
)


def matches_ignore(path: Path, root: Path, patterns: Iterable[str]) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    relative_text = relative.as_posix()
    for pattern in patterns:
        if fnmatch(path.name, pattern) or fnmatch(relative_text, pattern):
            return True
        if any(fnmatch(part, pattern) for part in relative.parts):
            return True
    return False
