"""Security policy helpers."""
from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Optional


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


def interpreter_prefix(interpreter: Optional[Path] = None) -> Path:
    if interpreter is not None and Path(interpreter).resolve() != Path(sys.executable).resolve():
        return Path(interpreter).resolve().parent.parent
    return Path(sys.prefix).resolve()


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


def active_venv_for_project(project_root: Path) -> Optional[Path]:
    if not in_virtualenv():
        return None
    current = Path(sys.executable)
    if is_project_venv_interpreter(current, project_root) and is_valid_project_venv(project_root):
        return project_venv_path(project_root)
    return None


def select_install_interpreter(project_root: Path, require_venv: bool = True, force: bool = False) -> tuple[Optional[Path], str]:
    """
    Select the interpreter allowed to mutate dependencies.

    Default installs target only project_root/.venv. Force uses the current
    interpreter for explicit manual overrides.
    """
    root = project_root.resolve()
    approved_venv = project_venv_path(root)
    approved_python = venv_python_path(approved_venv)
    current = Path(sys.executable).resolve()

    if require_venv and not force:
        if is_valid_project_venv(root):
            return approved_python, ""
        if is_project_venv_interpreter(current, root) and (approved_venv / "pyvenv.cfg").is_file():
            return current, ""
        return None, f"install requires approved project virtual environment: {approved_venv}"

    if force:
        return current, "venv policy bypassed by force"

    return current, ""


def safe_subprocess_run(args: Iterable[str], **kwargs) -> subprocess.CompletedProcess:
    """Central subprocess gate: argument lists only, never shell=True."""
    command = list(args)
    if not command or not all(isinstance(part, str) for part in command):
        raise ValueError("subprocess command must be a non-empty list of strings")
    if kwargs.get("shell"):
        raise ValueError("shell=True is not allowed")
    kwargs["shell"] = False
    return subprocess.run(command, **kwargs)
