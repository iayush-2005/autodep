from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from autodep import checker, findings, installer, scanner, writer
from autodep.core.base_adapter import BaseAdapter
from autodep.core.config import Config
from autodep.core.ignore import is_generated_folder, matches_ignore
from autodep.core.models import (
    DEV,
    OPTIONAL,
    RUNTIME,
    AdapterResult,
    DependencyCandidate,
    InstallPlan,
    InstallResult,
    ScanIssue,
    ScanResult,
    ScriptScan,
    WritePlan,
)
from autodep.core.policy import forced_interpreter, project_venv_path, resolve_root
from autodep.declared import Declarations, read_declarations, read_script_header
from autodep.environment import Environment, current, from_venv
from autodep.guard import PRIVATE, UNCHECKED, Verdict, pinned_version, vet_all
from autodep.import_utils import LocalModules, Resolver, group_dependencies
from autodep.names import canonical
from autodep.packages import is_popular
from autodep.pypi import PyPIClient

_PROJECT_FILES = ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile")


class PythonAdapter(BaseAdapter):
    def __init__(self, client_for: Callable[[Config], PyPIClient] | None = None) -> None:
        self._client_for = client_for or (lambda config: PyPIClient(offline=config.offline))

    @property
    def name(self) -> str:
        return "python"

    def detect(self, project_path: Path, config: Config) -> bool:
        root = resolve_root(project_path)
        if self.name not in {adapter.lower() for adapter in config.enabled_adapters}:
            return False
        if any((root / name).is_file() for name in _PROJECT_FILES):
            return True
        for current_root, dirs, files in os.walk(root, followlinks=False):
            folder = Path(current_root)
            dirs[:] = [
                name
                for name in dirs
                if not matches_ignore(folder / name, root, config.ignore_patterns)
                and not (folder / name).is_symlink()
                and not is_generated_folder(folder / name)
            ]
            if any(name.endswith((".py", ".ipynb")) for name in files):
                return True
        return False

    # -- scanning -------------------------------------------------------------------------

    def environment(self, root: Path, config: Config) -> Environment:
        """Where installed packages are looked up: the project's .venv, or none at all."""
        if config.force:
            python = forced_interpreter()
            if python is None:
                return Environment()
            return from_venv(python.parent.parent) if os.environ.get("VIRTUAL_ENV") else current()
        venv = project_venv_path(root)
        return from_venv(venv) if (venv / "pyvenv.cfg").is_file() else Environment()

    def scan(
        self,
        project_path: Path,
        config: Config,
        environment: Environment | None = None,
        script: str = "",
    ) -> ScanResult:
        root = resolve_root(project_path)
        environment = environment or self.environment(root, config)
        declarations = Declarations() if script else read_declarations(root)
        if script:
            result = ScanResult(root=str(root))
            path = root / script
            result.imports = scanner.scan_file(path, path, root, result)
            neighbours = [item.name for item in root.glob("*.py")]
            local = LocalModules.from_paths([*neighbours, *_packages_beside(root)])
        else:
            result = scanner.scan_python_project(root, config)
            local = LocalModules.from_paths(result.files, declarations.project_name)
        result.declared = declarations.items
        result.incomplete = declarations.incomplete
        for file, problem in declarations.incomplete.items():
            result.issues.append(ScanIssue(file, "dependency_file", f"Only partly read: {problem}"))

        for file in [script] if script else sorted(result.script_headers):
            result.scripts.append(self._scan_script(file, result, local, environment, config))
        own_files = {item.file for item in result.scripts}
        resolver = Resolver(local, result.declared, environment, config.mapping)
        shared = [use for use in result.imports if use.file not in own_files]
        result.dependencies, result.unresolved = group_dependencies(shared, resolver)
        ignored = set(config.ignore)
        holders: list[ScanResult | ScriptScan] = [result, *result.scripts]
        for holder in holders:
            holder.dependencies = [
                item for item in holder.dependencies if canonical(item.name) not in ignored
            ]
        return result

    def _scan_script(
        self,
        file: str,
        result: ScanResult,
        local: LocalModules,
        environment: Environment,
        config: Config,
    ) -> ScriptScan:
        header = result.script_headers.get(file)
        declared, problem = read_script_header(header, file) if header is not None else ([], "")
        if problem:
            result.issues.append(ScanIssue(file, "dependency_file", problem))
        resolver = Resolver(local, declared, Environment(), config.mapping)
        uses = [use for use in result.imports if use.file == file]
        dependencies, unresolved = group_dependencies(uses, resolver)
        return ScriptScan(file, header is not None, declared, dependencies, unresolved)

    # -- the whole analysis ---------------------------------------------------------------

    def analyze(
        self,
        project_path: Path,
        config: Config,
        dry_run: bool = False,
        write: bool = False,
        script: str = "",
    ) -> AdapterResult:
        root = resolve_root(project_path)
        environment = self.environment(root, config)
        scan = self.scan(root, config, environment, script)
        check = checker.check_dependency_candidates(scan.dependencies, environment, scan.declared)
        undeclared = _undeclared(scan.dependencies, {canonical(i.name) for i in scan.declared})
        in_scripts = [
            item
            for unit in scan.scripts
            for item in _undeclared(unit.dependencies, {canonical(i.name) for i in unit.declared})
        ]

        client = self._client_for(config)
        verdicts = vet_all(
            [*undeclared, *in_scripts, *check.missing, *_worth_checking(scan)], client, config
        )
        result = AdapterResult(
            adapter=self.name,
            detected=True,
            scan=scan,
            check=check,
            environment=environment.label or None,
            findings=findings.find_problems(scan, environment, config, verdicts),
        )
        unchecked = [verdict.name for verdict in verdicts.values() if verdict.kind == UNCHECKED]
        if unchecked:
            shown = ", ".join(unchecked[:5]) + (", ..." if len(unchecked) > 5 else "")
            message = f"not checked, because PyPI did not answer: {shown}. Run autodep again"
            scan.issues.append(ScanIssue("", "network", message))
        if check.missing:
            result.install_plan = self._install_plan(root, check.missing, verdicts, config, dry_run)
        if write:
            result.write_plans = self._write_plans(root, scan, undeclared, verdicts, environment)
        return result

    def _install_plan(
        self,
        root: Path,
        missing: list[DependencyCandidate],
        verdicts: dict[str, Verdict],
        config: Config,
        dry_run: bool,
    ) -> InstallPlan:
        requirements, blocked = [], {}
        declared = {canonical(item.name): item for item in read_declarations(root).items}
        for item in missing:
            verdict = verdicts[canonical(item.name)]
            entry = declared.get(canonical(item.name))
            if verdict.blocked:
                blocked[item.name] = verdict.reason
            elif entry is not None and entry.requirement is None:
                blocked[item.name] = entry.manual
            else:
                requirements.append(item.requirement or item.name)
        return installer.build_install_plan(requirements, root, config, dry_run, blocked)

    def _write_plans(
        self,
        root: Path,
        scan: ScanResult,
        undeclared: list[DependencyCandidate],
        verdicts: dict[str, Verdict],
        environment: Environment,
    ) -> list[WritePlan]:
        def additions(
            items: list[DependencyCandidate], use_environment: bool
        ) -> list[writer.Addition]:
            chosen = []
            for item in items:
                verdict = verdicts[canonical(item.name)]
                if not verdict.blocked or verdict.kind == PRIVATE:
                    installed = environment.version(item.name) if use_environment else None
                    scope = RUNTIME if item.scope == RUNTIME else DEV
                    chosen.append(writer.Addition(item.name, installed or verdict.latest, scope))
            return chosen

        plans = writer.plan_project_writes(root, additions(undeclared, True))
        for unit in scan.scripts:
            new = _undeclared(unit.dependencies, {canonical(item.name) for item in unit.declared})
            wanted = additions(new, False)
            if wanted:
                plans.append(writer.plan_script_write(root, unit.file, wanted))
        return plans

    # -- changes, only after confirmation -------------------------------------------------

    def install(self, plan: InstallPlan, config: Config) -> InstallResult:
        return installer.install_plan(plan)

    def write(self, result: AdapterResult, project_path: Path) -> None:
        root = resolve_root(project_path)
        for plan in result.write_plans:
            if not plan.problem:
                writer.apply_write(root, plan)


def _undeclared(
    dependencies: list[DependencyCandidate], declared: set[str]
) -> list[DependencyCandidate]:
    return [
        item
        for item in dependencies
        if canonical(item.name) not in declared and item.scope != OPTIONAL
    ]


def _worth_checking(scan: ScanResult) -> list[DependencyCandidate]:
    """Declared packages that could be made up, or that are pinned to one exact version."""
    entries = [*scan.declared, *(item for unit in scan.scripts for item in unit.declared)]
    return [
        DependencyCandidate(name=item.name, reason="declared", requirement=item.requirement)
        for item in entries
        if not item.manual and (not is_popular(item.name) or pinned_version(item.requirement))
    ]


def _packages_beside(root: Path) -> list[str]:
    """Package folders next to a single script, without walking the whole tree."""
    return [f"{path.parent.name}/{path.name}" for path in root.glob("*/*.py")]
