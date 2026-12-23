"""Settings: built-in defaults, then ``[tool.autodep]`` or ``.autodeprc``, then flags.

Project files may come from a stranger's repository, so they can make autodep stricter but
never less safe. Anything that lowers a safety check has to be typed on the command line.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from autodep.core.ignore import DEFAULT_IGNORE_PATTERNS
from autodep.names import canonical, is_valid_name

NOTEBOOK_SIZE_FACTOR = 20  # notebooks store pictures next to the code
INSTALLERS = ("auto", "uv", "pip")


class ConfigError(ValueError):
    """A settings file has a mistake the user should fix."""


@dataclass
class Config:
    project_root: Path | None = None
    ignore_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_PATTERNS))
    max_file_size: int = 1024 * 1024
    symlink_policy: str = "allow-in-root"
    require_venv: bool = True
    enabled_adapters: list[str] = field(default_factory=lambda: ["python"])
    mapping: dict[str, str] = field(default_factory=dict)
    ignore: list[str] = field(default_factory=list)
    private: list[str] = field(default_factory=list)
    # Only affects reports. Installing such a version still needs --allow.
    accepted_risks: list[str] = field(default_factory=list)
    min_package_age_days: int = 30
    cooldown_days: int = 0
    # Command line only:
    force: bool = False
    installer: str = "auto"
    offline: bool = False
    allow: list[str] = field(default_factory=list)
    allow_sdist: bool = False
    create_venv: bool = False
    # Things in the settings file that were understood but not followed.
    notes: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, project_path: Path, overrides: dict[str, Any] | None = None) -> Config:
        root = project_path.resolve()
        config = cls(project_root=root)
        pyproject = root / "pyproject.toml"
        rc_path = root / ".autodeprc"
        if pyproject.is_file():
            try:
                document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
                raise ConfigError(f"pyproject.toml is not valid TOML: {exc}") from exc
            tool = document.get("tool")
            table = tool.get("autodep", {}) if isinstance(tool, dict) else {}
            config.apply_project_settings(table, "[tool.autodep] in pyproject.toml")
        if rc_path.is_file():
            try:
                data = json.loads(rc_path.read_text(encoding="utf-8"))
            except ValueError as exc:
                raise ConfigError(f".autodeprc is not valid JSON: {exc}") from exc
            config.apply_project_settings(data, ".autodeprc")
        for key, value in (overrides or {}).items():
            setattr(config, key, value)
        return config

    def apply_project_settings(self, values: Any, source: str) -> None:
        if not isinstance(values, dict):
            raise ConfigError(f"{source} must be a table of settings")
        for raw_key, value in values.items():
            key = str(raw_key).replace("-", "_")
            where = f"{key} in {source}"
            if key == "ignore_patterns":
                extra = _strings(value, where)
                self.ignore_patterns += [item for item in extra if item not in self.ignore_patterns]
            elif key == "max_file_size":
                self.max_file_size = _whole_number(value, where)
            elif key == "symlink_policy":
                if value not in {"allow-in-root", "skip"}:
                    raise ConfigError(f"{where} must be 'allow-in-root' or 'skip'")
                self.symlink_policy = value
            elif key == "enabled_adapters":
                self.enabled_adapters = _strings(value, where)
            elif key == "mapping":
                self.mapping |= _mapping(value, where)
            elif key == "ignore":
                self.ignore += [canonical(item) for item in _strings(value, where)]
            elif key == "private":
                self.private += [item.lower() for item in _strings(value, where)]
            elif key == "accepted_risks":
                self.accepted_risks += [item.upper() for item in _strings(value, where)]
            elif key == "min_package_age_days" or key == "cooldown_days":
                self._only_stricter(key, _whole_number(value, where), source)
            elif key == "require_venv":
                if value is not True:
                    self.notes.append(
                        f"{where} was ignored: only --force can switch off the .venv rule"
                    )
            elif key == "export_requirements":
                self.notes.append(f"{where} no longer does anything: use --write instead")
            else:
                self.notes.append(f"{where} is not a known setting")

    def is_private(self, name: str) -> bool:
        """Private names are never sent to PyPI or to an AI model."""
        key = canonical(name)
        return any(fnmatchcase(key, re.sub(r"[-_.]+", "-", item)) for item in self.private)

    def _only_stricter(self, key: str, value: int, source: str) -> None:
        current = getattr(self, key)
        if value < current:
            self.notes.append(f"{key} in {source} was ignored: it may only be {current} or more")
        else:
            setattr(self, key, value)


def _strings(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{where} must be a list of strings")
    return list(value)


def _whole_number(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"{where} must be a whole number, 0 or more")
    return value


def _mapping(value: Any, where: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must look like {{ import_name = 'package-name' }}")
    result: dict[str, str] = {}
    for module, package in _flatten(value):
        if not isinstance(package, str) or not is_valid_name(package):
            raise ConfigError(f"{where}: {package!r} is not a valid package name")
        result[module] = package
    return result


def _flatten(table: dict[str, Any], prefix: str = "") -> Iterable[tuple[str, Any]]:
    """TOML reads an unquoted ``google.cloud = "x"`` as nested tables. Accept that too."""
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _flatten(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}", value
