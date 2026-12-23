"""What a language has to provide so that the rest of autodep can work with it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from autodep.core.config import Config
from autodep.core.models import AdapterResult, InstallPlan, InstallResult


class BaseAdapter(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Short name used in results and settings."""

    @abstractmethod
    def detect(self, project_path: Path, config: Config) -> bool:
        """Can this adapter handle the project?"""

    @abstractmethod
    def analyze(
        self, project_path: Path, config: Config, dry_run: bool, write: bool, script: str
    ) -> AdapterResult:
        """Scan, compare and plan. Must not change the project or its environment."""

    @abstractmethod
    def install(self, plan: InstallPlan, config: Config) -> InstallResult:
        """Run a plan that the user has confirmed."""

    @abstractmethod
    def write(self, result: AdapterResult, project_path: Path) -> None:
        """Save the planned file changes that the user has confirmed."""
