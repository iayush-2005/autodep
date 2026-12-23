"""Plan and run installs with uv or pip."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from autodep.core.config import Config
from autodep.core.models import InstallPlan, InstallResult
from autodep.core.policy import (
    is_relative_to,
    project_venv_path,
    resolve_root,
    safe_subprocess_run,
    select_install_interpreter,
    venv_python_path,
)
from autodep.core.validation import split_valid_dependencies
from autodep.environment import from_venv

_ERROR_LINES = 15


def find_uv(root: Path) -> str | None:
    """Full path of uv, but never a program that lives inside the scanned project."""
    found = shutil.which("uv")
    return None if found is None or is_relative_to(Path(found), root) else found


def build_install_plan(
    requirements: Iterable[str],
    project_path: Path,
    config: Config,
    dry_run: bool = False,
    blocked: dict[str, str] | None = None,
) -> InstallPlan:
    """Check everything and write down the exact commands. Changes nothing."""
    root = resolve_root(project_path)
    accepted, rejected = split_valid_dependencies(requirements, allow_versions=True)
    venv = project_venv_path(root)
    plan = InstallPlan(
        dependencies=accepted,
        target=str(venv),
        rejected=rejected,
        dry_run=dry_run,
        blocked=dict(blocked or {}),
    )

    def refuse(reason: str) -> InstallPlan:
        plan.allowed, plan.reason = False, reason
        return plan

    if rejected:
        return refuse("some names were rejected by the safety rules")
    if not accepted:
        return refuse("every missing package was stopped") if blocked else plan

    uv = find_uv(root) if config.installer in {"auto", "uv"} else None
    if config.installer == "uv" and uv is None:
        return refuse(
            "uv is not installed (see https://docs.astral.sh/uv/), or use --installer pip"
        )
    plan.installer = "uv" if uv else "pip"

    creating = config.create_venv and not config.force and not venv.exists()
    if creating:
        interpreter: Path | None = venv_python_path(venv)
        plan.commands.append(
            [uv, "venv", str(venv)] if uv else [sys.executable, "-I", "-m", "venv", str(venv)]
        )
    else:
        interpreter, reason = select_install_interpreter(root, config.require_venv, config.force)
        if interpreter is None:
            return refuse(reason)
        plan.reason = reason
    plan.interpreter = str(interpreter)
    if config.force:
        plan.target = str(Path(plan.interpreter).parent.parent)

    if uv:
        command = [uv, "pip", "install", "--python", plan.interpreter]
    else:
        # -I keeps the current folder off Python's search path. Without it, a file named
        # pip.py in the scanned project would run instead of the real pip.
        command = [plan.interpreter, "-I", "-m", "pip", "install", "--disable-pip-version-check"]
        pip_version = None if creating else from_venv(Path(plan.target or "")).version("pip")
        if not creating and not config.force and pip_version is None:
            plan.commands.clear()
            return refuse("this .venv has no pip. Install uv, or recreate the .venv")
        if config.cooldown_days and (pip_version is None or int(pip_version.split(".")[0]) < 26):
            plan.commands.clear()
            return refuse("cooldown_days needs uv, or pip 26 or newer inside the .venv")
    if not config.allow_sdist:
        command += ["--only-binary", ":all:"]
    if config.cooldown_days:
        limit = datetime.now(UTC) - timedelta(days=config.cooldown_days)
        flag = "--exclude-newer" if uv else "--uploaded-prior-to"
        command += [flag, limit.strftime("%Y-%m-%dT%H:%M:%SZ")]
    plan.commands.append([*command, *accepted])
    return plan


def install_plan(plan: InstallPlan) -> InstallResult:
    """Run a plan that has already been checked and confirmed."""
    result = InstallResult(success=plan.allowed, plan=plan, rejected=dict(plan.rejected))
    if plan.dry_run or not plan.allowed or not plan.commands:
        result.skipped = list(plan.dependencies)
        result.message = plan.reason or "nothing was installed"
        return result
    for command in plan.commands:
        try:
            # Start from the home folder so that uv ignores settings such as a different
            # package index in the scanned project's own files.
            safe_subprocess_run(
                command, check=True, capture_output=True, text=True, cwd=Path.home()
            )
        except (subprocess.CalledProcessError, OSError) as exc:
            output = str(getattr(exc, "stderr", None) or exc).strip()
            result.success = False
            result.failed = list(plan.dependencies)
            result.message = "\n".join(output.splitlines()[-_ERROR_LINES:])
            if "--only-binary" in command and any(
                text in output
                for text in ("binary", "No matching dist", "no usable wheels", "no wheels")
            ):
                result.message += (
                    "\nautodep installs ready-made wheels only, because building a package runs "
                    "its code. If you trust these packages, add --allow-sdist."
                )
            return result
    result.installed = list(plan.dependencies)
    result.message = "installation complete"
    return result
