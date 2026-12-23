"""Compare what a project needs with what its environment has."""

from __future__ import annotations

from collections.abc import Iterable

from autodep.core.models import (
    OPTIONAL,
    CheckResult,
    DeclaredDependency,
    DependencyCandidate,
)
from autodep.environment import Environment, current
from autodep.names import canonical


def check_dependency_candidates(
    dependencies: Iterable[DependencyCandidate],
    environment: Environment,
    declared: Iterable[DeclaredDependency] = (),
) -> CheckResult:
    conditional = {canonical(item.name) for item in declared if item.conditional}
    result = CheckResult()
    for dependency in dependencies:
        if environment.version(dependency.name) is not None:
            result.installed.append(dependency)
        elif dependency.scope == OPTIONAL or canonical(dependency.name) in conditional:
            result.optional.append(dependency)
        else:
            result.missing.append(dependency)
    return result


def get_missing_modules(modules: Iterable[str]) -> list[str]:
    """Return the modules that the *current* environment cannot import."""
    import importlib.util

    def available(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError, AttributeError):
            return False

    environment = current()
    return [
        module
        for module in modules
        if environment.version(module) is None and not available(module)
    ]
