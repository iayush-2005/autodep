"""
Python Language Adapter.
"""
from pathlib import Path
from typing import List, Tuple

from autodep.core.base_adapter import BaseAdapter
from autodep import scanner, checker, installer, import_utils
from autodep.logger import get_logger

logger = get_logger("adapter.python")

class PythonAdapter(BaseAdapter):
    """
    Adapter for Python projects.
    Detects .py files, scans imports using AST, and installs via pip.
    """

    @property
    def name(self) -> str:
        return "Python"

    def detect(self, project_path: Path) -> bool:
        """
        Returns True if the directory contains .py files or python config files.
        """
        # 1. Check for source files
        if list(project_path.glob("*.py")):
            return True
        # 2. Check for configuration files
        if (project_path / "pyproject.toml").exists():
            return True
        if (project_path / "requirements.txt").exists():
            return True
        return False

    def scan(self, project_path: Path, ignore_patterns: List[str]) -> List[str]:
        """
        Scans .py files for imports, then normalizes them (e.g. sklearn -> scikit-learn).
        """
        logger.debug(f"Scanning {project_path} with ignores: {ignore_patterns}")

        # 1. Extract raw imports using the scanner module
        raw_imports = scanner.extract_imports_from_directory(project_path, ignore_patterns)

        # 2. Filter standard library and normalize names
        normalized = import_utils.filter_and_normalize_imports(raw_imports)
        return list(normalized)

    def check(self, dependencies: List[str]) -> Tuple[List[str], List[str]]:
        """
        Checks which of the normalized dependencies are installed in the active environment.
        """
        installed = []
        missing = []

        # Use the checker module to find missing deps
        missing_list = checker.get_missing_modules(set(dependencies))
        missing_set = set(missing_list)

        for dep in dependencies:
            if dep in missing_set:
                missing.append(dep)
            else:
                installed.append(dep)

        return installed, missing

    def install(self, missing_deps: List[str], project_path: Path = None) -> bool:
        """
        Installs missing dependencies via pip and updates requirements.txt.
        """
        if not missing_deps:
            return True

        logger.info(f"Delegate installation of {len(missing_deps)} packages to installer.")
        return installer.install_missing_modules(missing_deps, project_path)