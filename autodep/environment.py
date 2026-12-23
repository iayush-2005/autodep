"""Look at what is installed in a virtual environment by reading its files.

The environment's own Python is never started. An environment that came with a stranger's
project could run code the moment its interpreter starts.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from importlib import metadata
from pathlib import Path

from autodep.names import as_module, canonical, is_valid_name
from autodep.wheel import modules_from_paths


@dataclass
class Environment:
    """Installed packages under some folders. No folders means 'no environment'."""

    label: str = ""
    folders: list[str] = field(default_factory=list)

    @cached_property
    def _distributions(self) -> dict[str, metadata.Distribution]:
        found: dict[str, metadata.Distribution] = {}
        for distribution in metadata.distributions(path=self.folders) if self.folders else []:
            # An interrupted install can leave a damaged entry behind. Python 3.15 raises an
            # error for an empty one, and older versions return nothing.
            try:
                fields = distribution.metadata
            except FileNotFoundError:
                continue
            if not fields or "Name" not in fields or "Version" not in fields:
                continue
            if is_valid_name(fields["Name"]):
                found.setdefault(canonical(fields["Name"]), distribution)
        return found

    def version(self, name: str) -> str | None:
        distribution = self._distributions.get(canonical(name))
        return distribution.version if distribution else None

    def modules_of(self, name: str) -> list[str] | None:
        distribution = self._distributions.get(canonical(name))
        return _modules_of(name, distribution) if distribution else None

    @cached_property
    def providers(self) -> dict[str, list[str]]:
        """Import name -> installed packages that provide it."""
        result: dict[str, list[str]] = {}
        for distribution in self._distributions.values():
            name = distribution.metadata["Name"]
            for module in _modules_of(name, distribution):
                result.setdefault(module, []).append(name)
        return result


def _modules_of(name: str, distribution: metadata.Distribution) -> list[str]:
    declared = distribution.metadata.get_all("Import-Name") or []  # PEP 794
    names = [item.split(";")[0].strip() for item in declared if "private" not in item]
    if any(names):
        return [item for item in names if item]
    record = distribution.read_text("RECORD") or ""
    modules = modules_from_paths(line.rsplit(",", 2)[0].strip('"') for line in record.splitlines())
    if not modules:  # editable installs list no modules in RECORD
        modules = (distribution.read_text("top_level.txt") or "").split()
    return modules or [as_module(name)]


def site_packages(prefix: Path) -> list[str]:
    candidates: Iterable[Path] = [
        *sorted(prefix.glob("lib/python3*/site-packages")),
        prefix / "Lib" / "site-packages",
    ]
    return [str(path) for path in candidates if path.is_dir()]


def from_venv(prefix: Path) -> Environment:
    return Environment(label=str(prefix), folders=site_packages(prefix))


def current() -> Environment:
    """The environment autodep itself runs in. Used only with --force."""
    return Environment(label=sys.prefix, folders=[path for path in sys.path if path])
