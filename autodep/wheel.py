"""Work out which modules a wheel provides from its list of file names.

A wheel is a zip file. The zip index alone tells us what can be imported, so nothing is
unpacked and nothing is executed.
"""

from __future__ import annotations

from collections.abc import Iterable

_SUFFIXES = (".py", ".so", ".pyd")
# Folders that some wheels ship by accident. They are never the reason to install a package.
_JUNK = frozenset(
    [
        "tests",
        "test",
        "testing",
        "docs",
        "doc",
        "examples",
        "example",
        "samples",
        "benchmarks",
        "benchmark",
        "scripts",
        "bin",
        "lib",
        "build",
        "dist",
        "src",
        "setup",
        "conftest",
        "share",
        "include",
        "licenses",
        "license",
        "changelog",
        "readme",
    ]
)
# A folder without __init__.py but with many modules is one package, not a namespace.
_MAX_LOOSE_MODULES = 8


class _Node:
    def __init__(self) -> None:
        self.dirs: dict[str, _Node] = {}
        self.modules: set[str] = set()


def modules_from_paths(paths: Iterable[str]) -> list[str]:
    """Return import names, going below namespace packages ('google.cloud.storage')."""
    root = _Node()
    for path in paths:
        parts = [part for part in path.replace("\\", "/").split("/") if part]
        if not parts or ".." in parts:
            continue
        if parts[0].endswith(".data"):
            if len(parts) < 3 or parts[1] not in {"purelib", "platlib"}:
                continue
            parts = parts[2:]
        if parts[0].endswith((".dist-info", ".egg-info", ".libs")):
            continue
        if not parts[-1].endswith(_SUFFIXES):
            continue
        stem = parts[-1].split(".", 1)[0]
        if not stem.isidentifier() or not all(part.isidentifier() for part in parts[:-1]):
            continue
        node = root
        for part in parts[:-1]:
            node = node.dirs.setdefault(part, _Node())
        node.modules.add(stem)

    names: set[str] = {name for name in root.modules if _is_public(name)}
    for name, node in root.dirs.items():
        if _is_public(name):
            names.update(_package_names(name, node))
    return sorted(names)


def _is_public(name: str) -> bool:
    return not name.startswith("_") and name.lower() not in _JUNK


def _package_names(prefix: str, node: _Node) -> set[str]:
    if "__init__" in node.modules:
        return {prefix}
    if len(node.modules) > _MAX_LOOSE_MODULES:
        return {prefix}
    names = {f"{prefix}.{module}" for module in node.modules if not module.startswith("_")}
    for child, child_node in node.dirs.items():
        if child.startswith("_"):
            continue
        names |= _package_names(f"{prefix}.{child}", child_node)
    return names
