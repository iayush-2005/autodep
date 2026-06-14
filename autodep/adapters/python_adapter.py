from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Optional

from autodep import checker, import_utils, installer, scanner
from autodep.core.base_adapter import BaseAdapter
from autodep.core.config import Config
from autodep.core.ignore import matches_ignore
from autodep.core.models import CheckResult, DependencyCandidate, InstallPlan, InstallResult, ScanResult
from autodep.core.policy import resolve_root
from autodep.logger import get_logger

logger = get_logger("adapter.python")


class PythonAdapter(BaseAdapter):
    @property
    def name(self) -> str:
        return "python"

    @property
    def display_name(self) -> str:
        return "Python"

    def _config(self, project_path: Path, config: Optional[Config]) -> Config:
        root = resolve_root(project_path)
        active_config = config or Config(project_root=root)
        active_config.project_root = root
        return active_config

    def detect(self, project_path: Path, config: Optional[Config] = None) -> bool:
        root = resolve_root(project_path)
        active_config = self._config(root, config)
        if self.name not in {adapter.lower() for adapter in active_config.enabled_adapters}:
            return False

        if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file():
            return True

        for current_root, dirs, files in os.walk(str(root), followlinks=False):
            current_path = Path(current_root)
            dirs[:] = [
                dirname
                for dirname in dirs
                if not matches_ignore(current_path / dirname, root, active_config.ignore_patterns)
                and not (current_path / dirname).is_symlink()
            ]
            if any(filename.endswith(".py") for filename in files):
                return True
        return False

    def scan(self, project_path: Path, config: Optional[Config] = None, ignore_patterns=None) -> ScanResult:
        root = resolve_root(project_path)
        active_config = self._config(root, config)
        if ignore_patterns is not None:
            active_config.ignore_patterns = list(ignore_patterns)

        raw_result = scanner.scan_python_project(root, active_config)
        dependencies = import_utils.dependencies_from_imports(raw_result.dependencies, root, active_config)
        return ScanResult(
            dependencies=dependencies,
            scanned_files=raw_result.scanned_files,
            skipped_files=raw_result.skipped_files,
            issues=raw_result.issues,
            root=raw_result.root,
        )

    def check(self, dependencies: Iterable[DependencyCandidate], config: Optional[Config] = None) -> CheckResult:
        return checker.check_dependency_candidates(dependencies)

    def build_install_plan(
        self,
        missing: Iterable[DependencyCandidate],
        config: Config,
        dry_run: bool = False,
    ) -> InstallPlan:
        root = config.project_root or Path.cwd()
        return installer.build_pip_install_plan(
            [dependency.name for dependency in missing],
            project_path=root,
            config=config,
            dry_run=dry_run,
        )

    def install(self, plan: InstallPlan, config: Optional[Config] = None) -> InstallResult:
        if isinstance(plan, InstallPlan):
            result = installer.install_plan(plan)
            if (
                result.success
                and config is not None
                and config.export_requirements
                and config.project_root is not None
                and plan.dependencies
                and not plan.dry_run
            ):
                if not installer.export_requirements(config.project_root, interpreter=plan.interpreter, config=config):
                    result.message = f"{result.message}; requirements export failed"
            return result

        # Legacy callers may still pass dependency names directly.
        if isinstance(config, Config):
            project_path = config.project_root
        elif isinstance(config, Path):
            project_path = config
        else:
            project_path = None
        success = installer.install_missing_modules(plan, project_path=project_path)
        legacy_plan = installer.build_pip_install_plan(plan, project_path=project_path, force=True)
        return InstallResult(success=success, plan=legacy_plan)
