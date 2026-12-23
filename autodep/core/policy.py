"""Security policy helpers."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def resolve_root(project_path: Path) -> Path:
    root = project_path.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project path is not a directory: {root}")
    return root


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def ensure_within_root(path: Path, root: Path) -> Path:
    """Reject resolved paths outside the project root."""
    resolved = path.resolve()
    if not is_relative_to(resolved, root):
        raise ValueError(f"Path escapes project root: {path}")
    return resolved


def project_venv_path(project_root: Path) -> Path:
    return project_root.resolve() / ".venv"


def venv_python_path(venv_path: Path) -> Path:
    scripts_dir = "Scripts" if platform.system() == "Windows" else "bin"
    exe = "python.exe" if platform.system() == "Windows" else "python"
    return venv_path.resolve() / scripts_dir / exe


def in_virtualenv() -> bool:
    return hasattr(sys, "real_prefix") or (
        hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix
    )


def is_project_venv_interpreter(interpreter: Path, project_root: Path) -> bool:
    """Check the interpreter path before resolving possible venv symlinks."""
    interpreter_path = Path(interpreter).expanduser().absolute()
    try:
        interpreter_path.relative_to(project_venv_path(project_root))
        return True
    except ValueError:
        return False


def is_valid_project_venv(project_root: Path) -> bool:
    """Require pyvenv.cfg so an arbitrary .venv directory is not trusted."""
    venv_path = project_venv_path(project_root)
    return (venv_path / "pyvenv.cfg").is_file() and venv_python_path(venv_path).exists()


def active_venv_for_project(project_root: Path) -> Path | None:
    if not in_virtualenv():
        return None
    current = Path(sys.executable)
    if is_project_venv_interpreter(current, project_root) and is_valid_project_venv(project_root):
        return project_venv_path(project_root)
    return None


def _is_tool_install() -> bool:
    """True when pipx or `uv tool` put autodep in a private environment of its own."""
    prefix = Path(sys.prefix)
    return any((prefix / name).is_file() for name in ("pipx_metadata.json", "uv-receipt.toml"))


def forced_interpreter() -> Path | None:
    """The interpreter --force installs into: the activated environment, else our own."""
    active = os.environ.get("VIRTUAL_ENV")
    if active and (Path(active) / "pyvenv.cfg").is_file():
        return venv_python_path(Path(active))
    return None if _is_tool_install() else Path(sys.executable)


def select_install_interpreter(
    project_root: Path, require_venv: bool = True, force: bool = False
) -> tuple[Path | None, str]:
    """Pick the only Python that packages may be installed into, or explain why not."""
    root = project_root.resolve()
    if force or not require_venv:
        interpreter = forced_interpreter()
        if interpreter is None:
            return None, "--force needs an activated virtual environment to install into"
        return interpreter, "installing outside the project's .venv because of --force"

    venv = project_venv_path(root)
    if not is_valid_project_venv(root):
        return (
            None,
            "this project has no virtual environment (.venv); add --create-venv to make one",
        )
    python = venv_python_path(venv)
    if platform.system() != "Windows" and is_relative_to(python, root):
        # A normal .venv links to a Python elsewhere on the system. A program stored inside
        # the project is project code, and we never run project code.
        return None, "the .venv contains its own Python program; recreate it before installing"
    return python, ""


def safe_subprocess_run(args: Iterable[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """The only way autodep starts another program: a list of strings, never a shell."""
    command = list(args)
    if not command or not all(isinstance(part, str) for part in command):
        raise ValueError("subprocess command must be a non-empty list of strings")
    if kwargs.pop("shell", False):
        raise ValueError("shell=True is not allowed")
    return subprocess.run(command, shell=False, check=kwargs.pop("check", False), **kwargs)
