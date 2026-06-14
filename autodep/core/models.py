from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class DependencyCandidate:
    """Dependency inferred from project source."""

    name: str
    language: str = "python"
    import_name: Optional[str] = None
    source_files: List[str] = field(default_factory=list)
    confidence: str = "medium"
    reason: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "language": self.language,
            "import_name": self.import_name,
            "source_files": list(self.source_files),
            "confidence": self.confidence,
            "reason": self.reason,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class AdapterDetection:
    """Language adapter detection result."""

    adapter: str
    detected: bool
    confidence: float = 0.0
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "adapter": self.adapter,
            "detected": self.detected,
            "confidence": self.confidence,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ScanIssue:
    """Non-fatal scanner diagnostic."""

    path: str
    kind: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> Dict[str, str]:
        return {
            "path": self.path,
            "kind": self.kind,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass
class ScanResult:
    """Dependencies and diagnostics from one scan."""

    dependencies: List[DependencyCandidate] = field(default_factory=list)
    scanned_files: int = 0
    skipped_files: int = 0
    issues: List[ScanIssue] = field(default_factory=list)
    root: Optional[str] = None

    @property
    def parse_error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.kind == "parse_error")

    @property
    def dependency_names(self) -> List[str]:
        return [dependency.name for dependency in self.dependencies]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "root": self.root,
            "dependencies": [dependency.to_dict() for dependency in self.dependencies],
            "dependency_names": self.dependency_names,
            "scanned_files": self.scanned_files,
            "skipped_files": self.skipped_files,
            "parse_error_count": self.parse_error_count,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class CheckResult:
    """Installed and missing dependencies."""

    installed: List[DependencyCandidate] = field(default_factory=list)
    missing: List[DependencyCandidate] = field(default_factory=list)
    issues: List[ScanIssue] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "installed": [dependency.to_dict() for dependency in self.installed],
            "missing": [dependency.to_dict() for dependency in self.missing],
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class InstallPlan:
    """Install commands planned before mutation."""

    dependencies: List[str] = field(default_factory=list)
    commands: List[List[str]] = field(default_factory=list)
    interpreter: str = ""
    target: Optional[str] = None
    rejected: Dict[str, str] = field(default_factory=dict)
    allowed: bool = True
    reason: str = ""
    dry_run: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dependencies": list(self.dependencies),
            "commands": [list(command) for command in self.commands],
            "interpreter": self.interpreter,
            "target": self.target,
            "rejected": dict(self.rejected),
            "allowed": self.allowed,
            "reason": self.reason,
            "dry_run": self.dry_run,
        }


@dataclass
class InstallResult:
    """Install execution result."""

    success: bool
    plan: InstallPlan
    installed: List[str] = field(default_factory=list)
    failed: List[str] = field(default_factory=list)
    rejected: Dict[str, str] = field(default_factory=dict)
    skipped: List[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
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
    scan: Optional[ScanResult] = None
    check: Optional[CheckResult] = None
    install_plan: Optional[InstallPlan] = None
    install_result: Optional[InstallResult] = None
    issues: List[ScanIssue] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "adapter": self.adapter,
            "detected": self.detected,
            "scan": self.scan.to_dict() if self.scan else None,
            "check": self.check.to_dict() if self.check else None,
            "install_plan": self.install_plan.to_dict() if self.install_plan else None,
            "install_result": self.install_result.to_dict() if self.install_result else None,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class ProjectAnalysisResult:
    """Project-level orchestrator result."""

    project_root: str
    adapters: List[str] = field(default_factory=list)
    adapter_results: List[AdapterResult] = field(default_factory=list)
    active_venv: Optional[str] = None
    interpreter: str = ""
    dry_run: bool = False
    check_only: bool = False
    issues: List[ScanIssue] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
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
