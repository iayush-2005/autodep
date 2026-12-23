"""Runs the adapters. Analysing never changes anything; `apply` does, after confirmation."""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path

from autodep.core.base_adapter import BaseAdapter
from autodep.core.config import Config
from autodep.core.discovery import builtin_adapters
from autodep.core.models import ProjectAnalysisResult, ScanIssue
from autodep.core.policy import active_venv_for_project, resolve_root


class Orchestrator:
    def __init__(self, adapters: Iterable[BaseAdapter] | None = None) -> None:
        self.adapters = list(adapters) if adapters is not None else builtin_adapters()

    def analyze(
        self,
        project_path: Path,
        config: Config | None = None,
        dry_run: bool = False,
        check_only: bool = False,
        write: bool = False,
        script: str = "",
    ) -> ProjectAnalysisResult:
        root = resolve_root(project_path)
        active_config = config or Config.load(root)
        active_venv = active_venv_for_project(root)
        result = ProjectAnalysisResult(
            project_root=str(root),
            active_venv=str(active_venv) if active_venv else None,
            interpreter=sys.executable,
            dry_run=dry_run,
            check_only=check_only,
            issues=[ScanIssue("", "settings", note) for note in active_config.notes],
        )
        detected = [item for item in self.adapters if script or item.detect(root, active_config)]
        result.adapters = [adapter.name for adapter in detected]
        if not detected:
            message = "No Python files or dependency files found here"
            result.issues.append(ScanIssue(str(root), "adapter_detection", message, "error"))
        for adapter in detected:
            result.adapter_results.append(
                adapter.analyze(root, active_config, dry_run or check_only, write, script)
            )
        return result

    def apply(self, analysis: ProjectAnalysisResult, config: Config, install: bool = True) -> None:
        """Install, then write. A failed install leaves the dependency files alone."""
        by_name = {adapter.name: adapter for adapter in self.adapters}
        for result in analysis.adapter_results:
            adapter = by_name[result.adapter]
            plan = result.install_plan
            if install and plan is not None and plan.allowed and plan.commands:
                result.install_result = adapter.install(plan, config)
                if not result.install_result.success:
                    continue
            adapter.write(result, Path(analysis.project_root))
