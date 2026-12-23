from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

RUNTIME = "runtime"  # the program needs it
OPTIONAL = "optional"  # inside try/except ImportError or a version check
TYPING = "typing"  # only under `if TYPE_CHECKING`
DEV = "dev"  # only in tests, docs or build scripts


@dataclass(frozen=True)
class ImportUse:
    """One place where the project imports something."""

    module: str
    full_name: str  # 'google.cloud.storage' for `from google.cloud import storage`
    file: str
    line: int
    scope: str = RUNTIME

    def to_dict(self) -> dict[str, Any]:
        return {"module": self.module, "file": self.file, "line": self.line, "scope": self.scope}


@dataclass(frozen=True)
class DependencyCandidate:
    """Dependency inferred from project source."""

    name: str
    language: str = "python"
    import_name: str | None = None
    source_files: list[str] = field(default_factory=list)
    confidence: str = "medium"
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    scope: str = RUNTIME
    uses: list[ImportUse] = field(default_factory=list)
    # The full text from the project's dependency file ('flask>=3,<4'), if it is declared.
    requirement: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "language": self.language,
            "import_name": self.import_name,
            "source_files": list(self.source_files),
            "confidence": self.confidence,
            "reason": self.reason,
            "metadata": dict(self.metadata),
            "scope": self.scope,
            "requirement": self.requirement,
            "uses": [use.to_dict() for use in self.uses],
        }


@dataclass(frozen=True)
class ScanIssue:
    """Non-fatal scanner diagnostic."""

    path: str
    kind: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "kind": self.kind,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass(frozen=True)
class Finding:
    """A problem with a dependency. The codes are explained in the README."""

    code: str
    message: str
    package: str
    severity: str = "error"  # or "warning"
    file: str = ""
    line: int = 0
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "package": self.package,
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "hint": self.hint,
        }


@dataclass(frozen=True)
class DeclaredDependency:
    """One entry in a dependency file."""

    name: str
    file: str
    line: int = 0
    group: str = RUNTIME  # RUNTIME, DEV, or 'extra:<name>'
    # 'flask>=3,<4', safe to pass to an installer. None means autodep must not install it.
    requirement: str | None = None
    manual: str = ""  # why it is left to the user, when requirement is None
    conditional: bool = False  # has a marker such as `; python_version < "3.11"`
    locked: bool = False  # from a generated file that also lists indirect dependencies

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "file": self.file,
            "line": self.line,
            "group": self.group,
            "requirement": self.requirement,
        }


@dataclass
class ScriptScan:
    """A single file with its own dependency list in a `# /// script` header (PEP 723)."""

    file: str
    has_header: bool = False
    declared: list[DeclaredDependency] = field(default_factory=list)
    dependencies: list[DependencyCandidate] = field(default_factory=list)
    unresolved: list[ImportUse] = field(default_factory=list)


@dataclass
class ScanResult:
    """Dependencies and diagnostics from one scan."""

    dependencies: list[DependencyCandidate] = field(default_factory=list)
    scanned_files: int = 0
    skipped_files: int = 0
    issues: list[ScanIssue] = field(default_factory=list)
    root: str | None = None
    imports: list[ImportUse] = field(default_factory=list)
    declared: list[DeclaredDependency] = field(default_factory=list)
    # Dependency files that exist but could not be read completely, with the reason.
    incomplete: dict[str, str] = field(default_factory=dict)
    unresolved: list[ImportUse] = field(default_factory=list)
    scripts: list[ScriptScan] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    script_headers: dict[str, str] = field(default_factory=dict)

    @property
    def parse_error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.kind == "parse_error")

    @property
    def dependency_names(self) -> list[str]:
        return [dependency.name for dependency in self.dependencies]

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "dependencies": [dependency.to_dict() for dependency in self.dependencies],
            "dependency_names": self.dependency_names,
            "scanned_files": self.scanned_files,
            "skipped_files": self.skipped_files,
            "parse_error_count": self.parse_error_count,
            "issues": [issue.to_dict() for issue in self.issues],
            "declared": [item.to_dict() for item in self.declared],
            "unresolved": [use.to_dict() for use in self.unresolved],
            "scripts": [
                {
                    "file": script.file,
                    "dependencies": [item.to_dict() for item in script.dependencies],
                }
                for script in self.scripts
            ],
        }


@dataclass
class CheckResult:
    """Installed and missing dependencies."""

    installed: list[DependencyCandidate] = field(default_factory=list)
    missing: list[DependencyCandidate] = field(default_factory=list)
    # Not installed, but the project says it can live without them.
    optional: list[DependencyCandidate] = field(default_factory=list)
    issues: list[ScanIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": [dependency.to_dict() for dependency in self.installed],
            "missing": [dependency.to_dict() for dependency in self.missing],
            "optional": [dependency.to_dict() for dependency in self.optional],
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class InstallPlan:
    """Install commands planned before mutation."""

    dependencies: list[str] = field(default_factory=list)
    commands: list[list[str]] = field(default_factory=list)
    interpreter: str = ""
    target: str | None = None
    rejected: dict[str, str] = field(default_factory=dict)
    allowed: bool = True
    reason: str = ""
    dry_run: bool = False
    # Packages the safety guard stopped, with the reason. They are never in `commands`.
    blocked: dict[str, str] = field(default_factory=dict)
    installer: str = "pip"

    def to_dict(self) -> dict[str, Any]:
        return {
            "dependencies": list(self.dependencies),
            "commands": [list(command) for command in self.commands],
            "interpreter": self.interpreter,
            "target": self.target,
            "rejected": dict(self.rejected),
            "allowed": self.allowed,
            "reason": self.reason,
            "dry_run": self.dry_run,
            "blocked": dict(self.blocked),
            "installer": self.installer,
        }


@dataclass
class WritePlan:
    """New text for one dependency file, worked out before anything is saved."""

    path: str
    added: list[str] = field(default_factory=list)
    before: str = ""
    after: str = ""
    created: bool = False
    problem: str = ""
    written: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "added": list(self.added),
            "created": self.created,
            "problem": self.problem,
            "written": self.written,
        }


@dataclass
class InstallResult:
    """Install execution result."""

    success: bool
    plan: InstallPlan
    installed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "installed": list(self.installed),
            "failed": list(self.failed),
            "rejected": dict(self.rejected),
            "skipped": list(self.skipped),
            "message": self.message,
            "plan": self.plan.to_dict(),
        }


@dataclass
class AdapterResult:
    """End-to-end result for one adapter."""

    adapter: str
    detected: bool = False
    scan: ScanResult | None = None
    check: CheckResult | None = None
    install_plan: InstallPlan | None = None
    install_result: InstallResult | None = None
    issues: list[ScanIssue] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    write_plans: list[WritePlan] = field(default_factory=list)
    environment: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter,
            "detected": self.detected,
            "scan": self.scan.to_dict() if self.scan else None,
            "check": self.check.to_dict() if self.check else None,
            "install_plan": self.install_plan.to_dict() if self.install_plan else None,
            "install_result": self.install_result.to_dict() if self.install_result else None,
            "findings": [finding.to_dict() for finding in self.findings],
            "write_plans": [plan.to_dict() for plan in self.write_plans],
            "environment": self.environment,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class ProjectAnalysisResult:
    """Project-level orchestrator result."""

    project_root: str
    adapters: list[str] = field(default_factory=list)
    adapter_results: list[AdapterResult] = field(default_factory=list)
    active_venv: str | None = None
    interpreter: str = ""
    dry_run: bool = False
    check_only: bool = False
    issues: list[ScanIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_root": self.project_root,
            "adapters": list(self.adapters),
            "active_venv": self.active_venv,
            "interpreter": self.interpreter,
            "dry_run": self.dry_run,
            "check_only": self.check_only,
            "adapter_results": [result.to_dict() for result in self.adapter_results],
            "issues": [issue.to_dict() for issue in self.issues],
        }
