"""Print the changelog entry for a version, and fail when the versions do not agree.

    python scripts/release_notes.py v0.2.0

The release workflow runs this first, so a wrong tag stops before anything is built.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package_version() -> str:
    text = (ROOT / "autodep/__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__ = "([^"]+)"', text)
    return match[1] if match else ""


def notes_for(version: str, changelog: str) -> str:
    """The text between this version's heading and the next one."""
    heading = rf"^## {re.escape(version)} - \d{{4}}-\d{{2}}-\d{{2}}$\n(.*?)(?=^## |\Z)"
    match = re.search(heading, changelog, re.MULTILINE | re.DOTALL)
    return match[1].strip() if match else ""


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: release_notes.py TAG", file=sys.stderr)
        return 2
    version = sys.argv[1].removeprefix("v")
    if version != package_version():
        print(f"the tag says {version}, but autodep is {package_version()}", file=sys.stderr)
        return 1
    notes = notes_for(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    if not notes:
        print(f"CHANGELOG.md has no dated entry for {version}", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
