"""Central rules for what is never scanned."""

from __future__ import annotations

import re
from collections.abc import Iterable
from fnmatch import translate
from functools import lru_cache
from os.path import normcase
from pathlib import Path

DEFAULT_IGNORE_PATTERNS = (
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    "__pypackages__",
    ".ipynb_checkpoints",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".pixi",
    ".eggs",
    "*.egg-info",
    "site-packages",
    ".venv",
)

# These are usually generated folders, but they are also normal names for a package. An
# __init__.py inside shows that it is real code.
AMBIGUOUS_FOLDERS = frozenset({"build", "dist", "env", "venv"})


def is_generated_folder(path: Path) -> bool:
    if (path / "pyvenv.cfg").is_file() or (path / "conda-meta").is_dir():
        return True
    return path.name in AMBIGUOUS_FOLDERS and not (path / "__init__.py").is_file()


@lru_cache(maxsize=32)
def _compiled(patterns: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(translate(normcase(pattern)) for pattern in patterns) or r"(?!)")


def matches_ignore(path: Path, root: Path, patterns: Iterable[str]) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True
    ignored = _compiled(tuple(patterns))
    if ignored.match(normcase(relative.as_posix())):
        return True
    return any(ignored.match(normcase(part)) for part in relative.parts)
