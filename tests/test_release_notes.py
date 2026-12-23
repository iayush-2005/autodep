from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from autodep import __version__

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/release_notes.py"


def run(*arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT), *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_notes_for_the_current_version() -> None:
    done = run(f"v{__version__}")
    assert done.returncode == 0, done.stderr
    assert "###" in done.stdout
    assert "\n## " not in done.stdout


@pytest.mark.parametrize("arguments", [("v99.0.0",), (), ("a", "b")])
def test_wrong_tags_stop_the_release(arguments: tuple[str, ...]) -> None:
    done = run(*arguments)
    assert done.returncode != 0
    assert done.stdout == ""
