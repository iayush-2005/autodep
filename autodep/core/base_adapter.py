"""Adapter contract for language support."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterable

from autodep.core.config import Config
from autodep.core.models import CheckResult, DependencyCandidate, InstallPlan, InstallResult, ScanResult

class BaseAdapter(ABC):
    """Language adapters implement detection, scanning, checking, and installs."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable adapter name used in results and config."""
        pass

    @abstractmethod
    def detect(self, project_path: Path, config: Config) -> bool:
        """Return True when this adapter can handle the project."""
        pass

    @abstractmethod
    def scan(self, project_path: Path, config: Config) -> ScanResult:
        """Scan without mutating the project or environment."""
        pass

    @abstractmethod
    def check(self, dependencies: Iterable[DependencyCandidate], config: Config) -> CheckResult:
        """Compare candidates with the current environment."""
        pass

    @abstractmethod
    def build_install_plan(
        self,
        missing: Iterable[DependencyCandidate],
        config: Config,
        dry_run: bool = False,
    ) -> InstallPlan:
        """Build an install plan without mutating anything."""
        pass

    @abstractmethod
    def install(self, plan: InstallPlan, config: Config) -> InstallResult:
        """Execute a previously built plan."""
        pass
