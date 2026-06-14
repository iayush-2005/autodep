"""Core scan/check/install-plan orchestration."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable, List, Optional

from autodep.core.base_adapter import BaseAdapter
from autodep.core.config import Config
from autodep.core.discovery import builtin_adapters
from autodep.core.models import AdapterResult, ProjectAnalysisResult, ScanIssue
from autodep.core.policy import active_venv_for_project, resolve_root


class Orchestrator:
    def __init__(self, adapters: Optional[Iterable[BaseAdapter]] = None) -> None:
        self.adapters: List[BaseAdapter] = list(adapters) if adapters is not None else builtin_adapters()

    def detect_adapters(self, project_root: Path, config: Config) -> List[BaseAdapter]:
        detected: List[BaseAdapter] = []
        for adapter in self.adapters:
            if adapter.detect(project_root, config):
                detected.append(adapter)
        return detected

    def analyze(
        self,
        project_path: Path,
        config: Optional[Config] = None,
        dry_run: bool = False,
        check_only: bool = False,
    ) -> ProjectAnalysisResult:
        root = resolve_root(project_path)
        active_config = config or Config.load(root)
        active_config.project_root = root

        active_venv = active_venv_for_project(root)
        result = ProjectAnalysisResult(
            project_root=str(root),
            active_venv=str(active_venv) if active_venv else None,
            interpreter=sys.executable,
            dry_run=dry_run,
            check_only=check_only,
        )

        detected = self.detect_adapters(root, active_config)
        result.adapters = [adapter.name for adapter in detected]
        if not detected:
            result.issues.append(
                ScanIssue(
                    path=str(root),
                    kind="adapter_detection",
                    message="No supported adapter detected",
                    severity="error",
                )
            )
            return result

        for adapter in detected:
            adapter_result = AdapterResult(adapter=adapter.name, detected=True)
            scan = adapter.scan(root, active_config)
            check = adapter.check(scan.dependencies, active_config)
            adapter_result.scan = scan
            adapter_result.check = check

            if check.missing:
                adapter_result.install_plan = adapter.build_install_plan(
                    check.missing,
                    active_config,
                    dry_run=dry_run or check_only,
                )

            result.adapter_results.append(adapter_result)

        return result

    def execute_install_plans(
        self,
        analysis: ProjectAnalysisResult,
        config: Config,
    ) -> ProjectAnalysisResult:
        adapter_by_name = {adapter.name: adapter for adapter in self.adapters}
        for adapter_result in analysis.adapter_results:
            plan = adapter_result.install_plan
            if plan is None or not plan.dependencies:
                continue
            adapter = adapter_by_name.get(adapter_result.adapter)
            if adapter is None:
                adapter_result.issues.append(
                    ScanIssue(
                        path=analysis.project_root,
                        kind="adapter_missing",
                        message=f"Adapter not available for install: {adapter_result.adapter}",
                        severity="error",
                    )
                )
                continue
            adapter_result.install_result = adapter.install(plan, config)
        return analysis
