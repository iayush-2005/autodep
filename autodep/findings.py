"""Compare what the code imports with what the project declares."""

from __future__ import annotations

from collections.abc import Iterable

from autodep.core.config import Config
from autodep.core.models import (
    DEV,
    OPTIONAL,
    RUNTIME,
    DeclaredDependency,
    DependencyCandidate,
    Finding,
    ImportUse,
    ScanResult,
)
from autodep.environment import Environment
from autodep.guard import SUSPICIOUS, VULNERABLE, Verdict
from autodep.import_utils import REMOVED_STDLIB, modules_of, top_level_module
from autodep.names import canonical
from autodep.packages import package_for_import

RULES = {
    "AD001": ("undeclared", "The code imports a package that no dependency file lists"),
    "AD002": ("unused", "A dependency file lists a package that the code never imports"),
    "AD003": ("misplaced", "The program needs a package that is only listed for development"),
    "AD004": ("suspicious", "A package name looks made up, misspelled or too new to trust"),
    "AD005": ("vulnerable", "This version of a package has a known security problem"),
    "AD006": ("unresolved", "autodep cannot tell which package provides an import"),
}

# Packages that work without being imported: build tools, servers, plugins, type stubs.
_NEVER_IMPORTED = frozenset(
    [
        "pip",
        "setuptools",
        "wheel",
        "build",
        "twine",
        "hatchling",
        "flit-core",
        "poetry-core",
        "gunicorn",
        "uvicorn",
        "hypercorn",
        "daphne",
        "waitress",
        "gevent",
        "ipython",
        "ipykernel",
        "jupyter",
        "jupyterlab",
        "notebook",
        "black",
        "ruff",
        "flake8",
        "isort",
        "mypy",
        "pyright",
        "pylint",
        "pre-commit",
        "tox",
        "nox",
        "pytest",
        "coverage",
        "psycopg",
        "psycopg2-binary",
        "psycopg-binary",
        "python-multipart",
        "email-validator",
        "greenlet",
        "cryptography",
        "openpyxl",
        "lxml",
        "pyarrow",
        "tzdata",
        "opentelemetry-distro",
    ]
)


_HELPER_FOLDERS = {"scripts", "tools", "ci", "maint", "fuzz", "profiling"}


def find_problems(
    scan: ScanResult,
    environment: Environment,
    config: Config,
    verdicts: dict[str, Verdict],
) -> list[Finding]:
    findings = _compare(scan.dependencies, scan.declared, environment, scan.incomplete)
    findings += _unresolved(scan.unresolved)
    for script in scan.scripts:
        findings += _compare(script.dependencies, script.declared, environment, {}, script.file)
        findings += _unresolved(script.unresolved)
    stopped = _guard_findings(scan, verdicts, set(config.accepted_risks))
    # "Add this package" would be bad advice for a name that looks fake.
    fake = {item.package for item in stopped if item.code == "AD004"}
    findings = [item for item in findings if item.code != "AD001" or item.package not in fake]
    findings += stopped
    ignored = set(config.ignore)
    kept = [item for item in findings if canonical(item.package) not in ignored]
    return sorted(
        set(kept), key=lambda item: (item.code, item.package.lower(), item.file, item.line)
    )


def _compare(
    used: Iterable[DependencyCandidate],
    declared: list[DeclaredDependency],
    environment: Environment,
    incomplete: dict[str, str],
    script: str = "",
) -> list[Finding]:
    findings: list[Finding] = []
    groups: dict[str, set[str]] = {}
    for item in declared:
        groups.setdefault(canonical(item.name), set()).add(item.group)
    used_names = set()
    for candidate in used:
        key = canonical(candidate.name)
        used_names.add(key)
        if candidate.scope == OPTIONAL:
            continue
        use = next(use for use in candidate.uses if use.scope == candidate.scope)
        if key not in groups:
            findings.append(_undeclared(candidate, use, environment, bool(incomplete), script))
        elif (
            candidate.scope == RUNTIME and groups[key] == {DEV} and not _only_in_helpers(candidate)
        ):
            findings.append(
                Finding(
                    "AD003",
                    f"{candidate.name} is imported by the program but only listed for development",
                    candidate.name,
                    file=use.file,
                    line=use.line,
                    hint="move it to the normal dependencies",
                )
            )
    findings += [
        _unused(item, environment)
        for item in declared
        if canonical(item.name) not in used_names
        # Extras are often drivers and plugins that are loaded by name.
        and item.group == RUNTIME
        and not item.locked
        and not _works_without_import(item.name)
    ]
    return findings


def _only_in_helpers(candidate: DependencyCandidate) -> bool:
    """Scripts for maintainers may use development packages."""
    uses = [use for use in candidate.uses if use.scope == RUNTIME]
    return all(_HELPER_FOLDERS & set(use.file.split("/")[:-1]) for use in uses)


def _undeclared(
    candidate: DependencyCandidate,
    use: ImportUse,
    environment: Environment,
    unsure: bool,
    script: str,
) -> Finding:
    module = top_level_module(use.module)
    shown = candidate.name if module == candidate.name else f"{candidate.name} (import {module})"
    hint = "run autodep --write to add it"
    if not script and environment.version(candidate.name):
        hint = "it only works here because it happens to be installed; " + hint
    if unsure:
        hint = "some dependency files could not be read completely, so check this one by hand"
    error = candidate.scope == RUNTIME and not unsure
    where = "the script header does not list it" if script else "it is not declared"
    return Finding(
        "AD001",
        f"{shown} is imported but {where}",
        candidate.name,
        "error" if error else "warning",
        use.file,
        use.line,
        hint,
    )


def _unused(item: DeclaredDependency, environment: Environment) -> Finding:
    modules = modules_of(item.name, environment)
    certain = f"(import {', '.join(modules[:3])})" if modules else "(import name unknown)"
    return Finding(
        "AD002",
        f"{item.name} is declared but never imported {certain}",
        item.name,
        "warning",
        item.file,
        item.line,
        'remove it, or add it to "ignore" if something else needs it',
    )


def _works_without_import(name: str) -> bool:
    key = canonical(name)
    return (
        key in _NEVER_IMPORTED
        or key.startswith(("types-", "pytest-", "flake8-", "sphinx-", "mkdocs-", "nvidia-"))
        or key.endswith(("-stubs", "-binary"))
    )


def _unresolved(uses: Iterable[ImportUse]) -> list[Finding]:
    findings = []
    seen = set()
    for use in uses:
        if use.module in seen:
            continue
        seen.add(use.module)
        top = top_level_module(use.module)
        if top in REMOVED_STDLIB:
            message = f"{top} was removed from Python {REMOVED_STDLIB[top]}"
            replacement = package_for_import(top)
            hint = "replace it" + (f", or declare {replacement}" if replacement else "")
        else:
            message = f"no known package provides {use.full_name}"
            hint = "add the right package under [tool.autodep.mapping]"
        findings.append(Finding("AD006", message, top, "warning", use.file, use.line, hint))
    return findings


def _guard_findings(
    scan: ScanResult, verdicts: dict[str, Verdict], accepted: set[str]
) -> list[Finding]:
    places: dict[str, tuple[str, int]] = {}
    for candidate in [*scan.dependencies, *(d for s in scan.scripts for d in s.dependencies)]:
        if candidate.uses:
            use = candidate.uses[0]
            places.setdefault(canonical(candidate.name), (use.file, use.line))
    for item in [*(d for s in scan.scripts for d in s.declared), *scan.declared]:
        places[canonical(item.name)] = (item.file, item.line)

    declared = {canonical(item.name) for item in scan.declared}
    only_dev = {canonical(i.name) for i in scan.dependencies if i.scope != RUNTIME} - declared

    findings = []
    for key, verdict in verdicts.items():
        file, line = places.get(key, ("", 0))
        known = {item.id.upper() for item in verdict.vulnerabilities}
        if known and known <= accepted:
            continue
        if verdict.warning or verdict.kind == VULNERABLE:
            severity = "error" if verdict.kind == VULNERABLE else "warning"
            text = f"{verdict.name}: {verdict.reason or verdict.warning}"
            hint = "read about it first; if it cannot affect you, add it to accepted_risks"
            findings.append(Finding("AD005", text, verdict.name, severity, file, line, hint))
        elif verdict.kind == SUSPICIOUS:
            # Imports in test data are often made up on purpose.
            severity = "warning" if key in only_dev else "error"
            text = f"{verdict.name}: {verdict.reason}"
            findings.append(Finding("AD004", text, verdict.name, severity, file, line))
    return findings
