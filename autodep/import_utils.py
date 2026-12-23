"""Decide what each import is: standard library, the project's own code, or a package."""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PurePosixPath

from autodep import packages
from autodep.core.config import Config
from autodep.core.models import (
    DEV,
    OPTIONAL,
    RUNTIME,
    TYPING,
    DeclaredDependency,
    DependencyCandidate,
    ImportUse,
    ScanResult,
)
from autodep.core.policy import resolve_root
from autodep.environment import Environment
from autodep.names import as_module, canonical, is_valid_name, prefixes

# Modules that left the standard library, and the version that dropped them. Without this
# list, `import cgi` would look like a package that should be installed.
REMOVED_STDLIB = {
    **dict.fromkeys(["asynchat", "asyncore", "distutils", "imp", "smtpd"], "3.12"),
    **dict.fromkeys(
        [
            "aifc",
            "audioop",
            "cgi",
            "cgitb",
            "chunk",
            "crypt",
            "imghdr",
            "lib2to3",
            "mailcap",
            "msilib",
            "nis",
            "nntplib",
            "ossaudiodev",
            "pipes",
            "sndhdr",
            "spwd",
            "sunau",
            "telnetlib",
            "uu",
            "xdrlib",
        ],
        "3.13",
    ),
}
# Removed modules are left out on every Python version, so results do not depend on which
# Python runs autodep.
STDLIB_MODULES = (
    frozenset(sys.stdlib_module_names) | frozenset(sys.builtin_module_names)
) - REMOVED_STDLIB.keys()

# Modules that only exist inside a hosted notebook. They are not on PyPI.
HOSTED_MODULES = frozenset(
    {"google.colab", "kaggle_datasets", "kaggle_gcp", "kaggle_secrets", "kaggle_web_client"}
)

# How sure we are that the import really belongs to the package.
DECLARED, INSTALLED, KNOWN, GUESS = "declared", "installed", "known", "guess"
_CONFIDENCE = {DECLARED: "high", INSTALLED: "high", KNOWN: "high", GUESS: "low"}
_SCOPE_ORDER = (RUNTIME, DEV, TYPING, OPTIONAL)


def top_level_module(module: str) -> str:
    return (module or "").split(".", 1)[0]


def is_hosted_module(module: str) -> bool:
    return any(name in HOSTED_MODULES for name in prefixes(module))


def is_stdlib_module(module: str) -> bool:
    return top_level_module(module) in STDLIB_MODULES


# -- the project's own modules ----------------------------------------------------------


@dataclass
class LocalModules:
    """Which modules a file can import from the project itself."""

    files: set[str] = field(default_factory=set)
    folders: set[str] = field(default_factory=set)
    names: set[str] = field(default_factory=set)
    project_name: str = ""
    _known_bases: dict[str, list[str]] = field(default_factory=dict, repr=False)

    @classmethod
    def from_paths(cls, paths: Iterable[str], project_name: str = "") -> LocalModules:
        local = cls(project_name=as_module(project_name) if project_name else "")
        for text in paths:
            path = PurePosixPath(text)
            if path.suffix == ".ipynb":
                # import-ipynb can import notebooks, but a real package with the same name
                # wins. So the name is only kept to stop autodep from guessing a package.
                local.names.add(path.stem)
                continue
            if path.suffix != ".py":
                continue
            local.files.add(text)
            local.names.add(path.stem)
            for parent in path.parents:
                if parent.name:
                    local.folders.add(parent.as_posix())
                    local.names.add(parent.name)
        return local

    @cached_property
    def _source_folders(self) -> list[str]:
        return [item for item in self.folders if PurePosixPath(item).name in {"src", "lib"}]

    def _bases(self, file: str) -> list[str]:
        """Folders Python would search: next to the file, its parents, and src layouts."""
        path = file.split("#")[0]
        if path not in self._known_bases:
            parents = [item.as_posix() for item in PurePosixPath(path).parents]
            own = ["" if item == "." else item for item in parents]
            self._known_bases[path] = list(dict.fromkeys([*own, "", *self._source_folders]))
        return self._known_bases[path]

    def _has(self, base: str, module: str) -> bool:
        path = "/".join(filter(None, [base, *module.split(".")]))
        return f"{path}.py" in self.files or f"{path}/__init__.py" in self.files

    def is_local(self, use: ImportUse) -> bool:
        """True only when Python would certainly pick the project's own module."""
        top = top_level_module(use.module)
        if top == self.project_name or top.endswith(("_pb2", "_pb2_grpc")):
            return True
        for base in self._bases(use.file):
            if self._has(base, top):
                return True
            # A folder without __init__.py loses against an installed package with the same
            # name, so it only counts when the exact submodule is there too.
            for name in {use.module, use.full_name} - {top}:
                path = "/".join(filter(None, [base, *name.split(".")]))
                if self._has(base, name) or path in self.folders:
                    return True
        return False


def discover_local_modules(project_path: Path, config: Config | None = None) -> set[str]:
    """All module names that exist somewhere in the project."""
    return local_modules(project_path, config).names


def local_modules(
    project_path: Path, config: Config | None = None, project_name: str = ""
) -> LocalModules:
    from autodep.scanner import python_files

    root = resolve_root(project_path)
    found = python_files(root, config or Config(project_root=root), ScanResult())
    paths = [path.relative_to(root).as_posix() for path, _ in found]
    return LocalModules.from_paths(paths, project_name)


# -- import -> package ------------------------------------------------------------------


@dataclass
class Resolver:
    """Answers 'which package provides this import?' from the best evidence available."""

    local: LocalModules = field(default_factory=LocalModules)
    declared: list[DeclaredDependency] = field(default_factory=list)
    environment: Environment = field(default_factory=Environment)
    mapping: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._declared_names = {canonical(item.name): item.name for item in self.declared}
        self._declared_modules: dict[str, str] = {}
        for item in self.declared:
            for module in modules_of(item.name, self.environment) or [as_module(item.name)]:
                self._declared_modules.setdefault(module, item.name)

    def resolve(self, use: ImportUse) -> tuple[str, str] | None:
        """Return (package, evidence), or None when nothing should be installed for it."""
        top = top_level_module(use.module)
        if not top or top.startswith("_") or not is_valid_name(top):
            return None
        if is_stdlib_module(top) or is_hosted_module(use.full_name) or self.local.is_local(use):
            return None

        names = prefixes(use.full_name)
        for name in names:
            if name in self.mapping:
                return self.mapping[name], KNOWN
        for name in names:
            if name in self._declared_modules:
                return self._declared_modules[name], DECLARED
        if canonical(top) in self._declared_names and not packages.is_namespace(top):
            return self._declared_names[canonical(top)], DECLARED
        for name in names:
            installed = self.environment.providers.get(name)
            if installed:
                same = [item for item in installed if as_module(item) == name]
                return (same or sorted(installed))[0], INSTALLED
        if top in REMOVED_STDLIB:
            return None
        for name in names:
            package = packages.package_for_import(name)
            if package:
                return package, KNOWN
        if top in self.local.names or packages.is_namespace(top):
            return None
        return top, GUESS

    def is_unresolved(self, use: ImportUse) -> bool:
        """An import that needs *something*, but we refuse to guess what."""
        top = top_level_module(use.module)
        if top.startswith("_") or is_stdlib_module(top) or self.local.is_local(use):
            return False
        if is_hosted_module(use.full_name):
            return False
        return top in REMOVED_STDLIB or (packages.is_namespace(top) and top not in self.local.names)


def modules_of(name: str, environment: Environment | None = None) -> list[str] | None:
    """Import names of a package, or None when we have no evidence."""
    installed = environment.modules_of(name) if environment else None
    return installed or packages.known_modules(name)


def group_dependencies(
    uses: Iterable[ImportUse], resolver: Resolver
) -> tuple[list[DependencyCandidate], list[ImportUse]]:
    """Turn many imports into one entry per package, plus the imports nobody provides."""
    grouped: dict[str, list[ImportUse]] = {}
    evidence: dict[str, tuple[str, str]] = {}
    unresolved: list[ImportUse] = []
    for use in uses:
        answer = resolver.resolve(use)
        if answer is None:
            if resolver.is_unresolved(use) and use.scope != OPTIONAL:
                unresolved.append(use)
            continue
        key = canonical(answer[0])
        evidence.setdefault(key, answer)
        grouped.setdefault(key, []).append(use)

    declared = {canonical(item.name): item for item in reversed(resolver.declared)}
    candidates = []
    for key in sorted(grouped):
        name, reason = evidence[key]
        found = sorted(grouped[key], key=lambda use: (use.file, use.line))
        scopes = {use.scope for use in found}
        entry = declared.get(key)
        modules = sorted({use.module for use in found})
        candidates.append(
            DependencyCandidate(
                name=entry.name if entry else name,
                import_name=modules[0],
                source_files=sorted({use.file for use in found}),
                confidence=_CONFIDENCE[reason],
                reason=reason,
                metadata={"imports": modules},
                scope=next(scope for scope in _SCOPE_ORDER if scope in scopes),
                uses=list(dict.fromkeys(found)),
                requirement=entry.requirement if entry else None,
            )
        )
    return candidates, list(dict.fromkeys(unresolved))


# -- small helpers for single names -----------------------------------------------------


def import_to_distribution(module: str) -> str | None:
    """Map one import name to a package without looking at any project."""
    name = (module or "").strip()
    answer = Resolver().resolve(ImportUse(name, name, "", 0))
    return answer[0] if answer else None


def filter_and_normalize_imports(
    imports: Iterable[str], project_path: Path | None = None, config: Config | None = None
) -> set[str]:
    local = local_modules(project_path, config) if project_path else LocalModules()
    resolver = Resolver(local=local)
    answers = (resolver.resolve(ImportUse(name, name, "", 0)) for name in imports)
    return {answer[0] for answer in answers if answer}
