from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from autodep.core.ignore import DEFAULT_IGNORE_PATTERNS


@dataclass
class Config:
    project_root: Optional[Path] = None
    ignore_patterns: List[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_PATTERNS))
    max_file_size: int = 1024 * 1024
    symlink_policy: str = "allow-in-root"
    require_venv: bool = True
    enabled_adapters: List[str] = field(default_factory=lambda: ["python"])
    export_requirements: bool = True
    force: bool = False

    @classmethod
    def load(cls, project_path: Path, overrides: Optional[Dict[str, Any]] = None) -> "Config":
        """Load defaults plus a JSON .autodeprc when present."""
        root = project_path.resolve()
        config = cls(project_root=root)
        rc_path = root / ".autodeprc"

        if rc_path.is_file():
            data = json.loads(rc_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(".autodeprc must contain a JSON object")
            config.apply(data)

        if overrides:
            config.apply(overrides)

        config.project_root = root
        return config

    def apply(self, values: Dict[str, Any]) -> None:
        """Ignore unknown keys so older versions can read newer config files."""
        if "ignore_patterns" in values:
            merged = list(DEFAULT_IGNORE_PATTERNS)
            for pattern in values["ignore_patterns"]:
                if pattern not in merged:
                    merged.append(str(pattern))
            self.ignore_patterns = merged
        if "max_file_size" in values:
            self.max_file_size = int(values["max_file_size"])
        if "symlink_policy" in values:
            self.symlink_policy = str(values["symlink_policy"])
        if "require_venv" in values:
            self.require_venv = bool(values["require_venv"])
        if "enabled_adapters" in values:
            self.enabled_adapters = [str(adapter) for adapter in values["enabled_adapters"]]
        if "export_requirements" in values:
            self.export_requirements = bool(values["export_requirements"])
        if "force" in values:
            self.force = bool(values["force"])

    def get_ignore_patterns(self) -> List[str]:
        return list(self.ignore_patterns)
