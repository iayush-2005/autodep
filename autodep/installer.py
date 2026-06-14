"""Safe pip install planning and requirements export."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List, Optional

from autodep.core.config import Config
from autodep.core.models import InstallPlan, InstallResult
from autodep.core.policy import (
    in_virtualenv,
    resolve_root,
    safe_subprocess_run,
    select_install_interpreter,
)
from autodep.core.validation import split_valid_dependencies
from autodep.logger import get_logger

logger = get_logger("installer")


def build_pip_install_plan(
    dependencies: Iterable[str],
    project_path: Optional[Path] = None,
    config: Optional[Config] = None,
    dry_run: bool = False,
    force: bool = False,
) -> InstallPlan:
    """Validate dependencies and build commands before mutation."""
    root = resolve_root(project_path or Path.cwd())
    active_config = config or Config(project_root=root)
    active_config.project_root = root
    effective_force = force or active_config.force

    accepted, rejected = split_valid_dependencies(dependencies)
    interpreter, policy_reason = select_install_interpreter(
        root,
        require_venv=active_config.require_venv,
        force=effective_force,
    )

    plan = InstallPlan(
        dependencies=accepted,
        interpreter=str(interpreter) if interpreter else sys.executable,
        target=str(root / ".venv"),
        rejected=rejected,
        dry_run=dry_run,
    )

    if rejected:
        plan.allowed = False
        plan.reason = "one or more dependency specs were rejected by safety policy"
        return plan

    if not accepted:
        plan.allowed = True
        plan.reason = "no dependencies to install"
        return plan

    if interpreter is None:
        plan.allowed = False
        plan.reason = policy_reason
        return plan

    plan.commands = [
        [
            str(interpreter),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            dependency,
        ]
        for dependency in accepted
    ]
    if policy_reason:
        plan.reason = policy_reason
    return plan


def install_plan(plan: InstallPlan) -> InstallResult:
    """Execute a plan that has already passed validation."""
    if plan.dry_run:
        return InstallResult(
            success=plan.allowed,
            plan=plan,
            rejected=dict(plan.rejected),
            skipped=list(plan.dependencies),
            message="dry run; no installation performed",
        )

    if not plan.allowed:
        return InstallResult(
            success=False,
            plan=plan,
            rejected=dict(plan.rejected),
            skipped=list(plan.dependencies),
            message=plan.reason,
        )

    installed: List[str] = []
    failed: List[str] = []

    for command in plan.commands:
        dependency = command[-1]
        try:
            safe_subprocess_run(
                command,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            installed.append(dependency)
            logger.info("Installed %s", dependency)
        except subprocess.CalledProcessError:
            failed.append(dependency)
            logger.error("Failed to install %s", dependency)

    return InstallResult(
        success=not failed,
        plan=plan,
        installed=installed,
        failed=failed,
        rejected=dict(plan.rejected),
        message="installation complete" if not failed else "one or more installs failed",
    )


def install_missing_modules(
    modules: Iterable[str],
    project_path: Optional[Path] = None,
    force: bool = False,
) -> bool:
    """Compatibility wrapper for legacy callers."""
    plan = build_pip_install_plan(modules, project_path=project_path, force=force)
    return install_plan(plan).success


def export_requirements(
    project_path: Path,
    interpreter: Optional[str] = None,
    config: Optional[Config] = None,
) -> bool:
    """Write requirements.txt through a temporary file and atomic replace."""
    root = resolve_root(project_path)
    active_config = config or Config(project_root=root)
    selected_interpreter = interpreter

    if selected_interpreter is None:
        candidate, reason = select_install_interpreter(
            root,
            require_venv=active_config.require_venv,
            force=active_config.force,
        )
        if candidate is None:
            logger.error("Cannot export requirements: %s", reason)
            return False
        selected_interpreter = str(candidate)

    req_file = root / "requirements.txt"
    backup_file = root / "requirements.txt.bak"
    temp_name: Optional[str] = None

    try:
        completed = safe_subprocess_run(
            [selected_interpreter, "-m", "pip", "freeze"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(root),
            prefix=".requirements.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_name = handle.name
            handle.write(completed.stdout)

        if req_file.exists():
            shutil.copy2(req_file, backup_file)
        os.replace(temp_name, req_file)
        temp_name = None
        return True
    except Exception as exc:
        logger.error("Failed to export requirements: %s", exc)
        return False
    finally:
        if temp_name and Path(temp_name).exists():
            Path(temp_name).unlink()
