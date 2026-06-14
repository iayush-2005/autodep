from __future__ import annotations

import importlib.util
from importlib import metadata
from typing import Iterable, List

from autodep.core.models import CheckResult, DependencyCandidate


def is_distribution_installed(distribution_name: str) -> bool:
    try:
        metadata.version(distribution_name)
        return True
    except metadata.PackageNotFoundError:
        return False
    except Exception:
        return False


def is_module_installed(module_name: str) -> bool:
    """Check module/distribution presence without importing project code."""
    if is_distribution_installed(module_name):
        return True
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def check_dependency_candidates(dependencies: Iterable[DependencyCandidate]) -> CheckResult:
    installed: List[DependencyCandidate] = []
    missing: List[DependencyCandidate] = []

    for dependency in dependencies:
        import_name = dependency.import_name or dependency.name
        if is_distribution_installed(dependency.name) or is_module_installed(import_name):
            installed.append(dependency)
        else:
            missing.append(dependency)

    return CheckResult(installed=installed, missing=missing)


def get_missing_modules(modules: Iterable[str]) -> List[str]:
    """Compatibility wrapper returning missing module/distribution names."""
    return [module for module in modules if not is_module_installed(module)]
