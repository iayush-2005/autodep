from __future__ import annotations

import os
import sys
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from typing import Iterable, List, Optional, Set

from autodep.core.config import Config
from autodep.core.ignore import matches_ignore
from autodep.core.models import DependencyCandidate
from autodep.core.policy import is_relative_to, resolve_root


BUILTIN_MODULES = frozenset(sys.builtin_module_names)

COMMON_STDLIB_MODULES = frozenset(
    {
        "abc",
        "argparse",
        "asyncio",
        "ast",
        "base64",
        "collections",
        "concurrent",
        "contextlib",
        "csv",
        "dataclasses",
        "datetime",
        "decimal",
        "email",
        "enum",
        "functools",
        "glob",
        "hashlib",
        "http",
        "importlib",
        "inspect",
        "io",
        "itertools",
        "json",
        "logging",
        "math",
        "multiprocessing",
        "os",
        "pathlib",
        "platform",
        "queue",
        "random",
        "re",
        "shutil",
        "socket",
        "sqlite3",
        "statistics",
        "string",
        "subprocess",
        "sys",
        "tempfile",
        "threading",
        "time",
        "tokenize",
        "traceback",
        "typing",
        "unittest",
        "urllib",
        "uuid",
        "xml",
        "zipfile",
    }
)

STDLIB_MODULES = frozenset(getattr(sys, "stdlib_module_names", set())) | BUILTIN_MODULES | COMMON_STDLIB_MODULES

PACKAGE_MAPPINGS = {
    "PIL": "Pillow",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "dotenv": "python-dotenv",
    "google.protobuf": "protobuf",
}


def top_level_module(module: str) -> str:
    return (module or "").split(".", 1)[0]


def is_stdlib_module(module: str) -> bool:
    return top_level_module(module) in STDLIB_MODULES


@lru_cache(maxsize=1)
def installed_import_to_distributions() -> dict:
    try:
        return metadata.packages_distributions()
    except Exception:
        return {}


def discover_local_modules(project_path: Path, config: Optional[Config] = None) -> Set[str]:
    """Find local modules so they are not mistaken for dependencies."""
    root = resolve_root(project_path)
    active_config = config or Config(project_root=root)
    local_modules: Set[str] = set()

    for current_root, dirs, files in os.walk(str(root), followlinks=False):
        current_path = Path(current_root)
        dirs[:] = [
            dirname
            for dirname in dirs
            if not matches_ignore(current_path / dirname, root, active_config.ignore_patterns)
            and not (current_path / dirname).is_symlink()
        ]

        for filename in files:
            if not filename.endswith(".py"):
                continue
            path = current_path / filename
            if matches_ignore(path, root, active_config.ignore_patterns):
                continue
            try:
                resolved = path.resolve(strict=True)
            except OSError:
                continue
            if not is_relative_to(resolved, root):
                continue

            if filename == "__init__.py":
                if path.parent != root:
                    local_modules.add(path.parent.name)
            else:
                local_modules.add(path.stem)

    return local_modules


def import_to_distribution(module: str, local_modules: Optional[Set[str]] = None) -> Optional[str]:
    """Map an import to a distribution, or None when it should not be installed."""
    if not module:
        return None

    stripped = module.strip()
    if not stripped or stripped.startswith("_"):
        return None

    top_level = top_level_module(stripped)
    if not top_level or top_level.startswith("_"):
        return None
    if local_modules and top_level in local_modules:
        return None
    if is_stdlib_module(top_level):
        return None
    if stripped in PACKAGE_MAPPINGS:
        return PACKAGE_MAPPINGS[stripped]
    if top_level in PACKAGE_MAPPINGS:
        return PACKAGE_MAPPINGS[top_level]

    distributions = installed_import_to_distributions().get(top_level, [])
    if len(distributions) == 1:
        return distributions[0]

    return top_level


def normalize_module_name(module: str) -> str:
    """Compatibility helper for older callers."""
    return import_to_distribution(module) or top_level_module(module)


def is_valid_module(module: str) -> bool:
    """Compatibility helper for older callers."""
    return import_to_distribution(module) is not None


def filter_and_normalize_imports(
    imports: Iterable[str],
    project_path: Optional[Path] = None,
    config: Optional[Config] = None,
) -> Set[str]:
    local_modules = discover_local_modules(project_path, config) if project_path else set()
    cleaned = set()
    for import_name in imports:
        dependency = import_to_distribution(import_name, local_modules)
        if dependency:
            cleaned.add(dependency)
    return cleaned


def dependencies_from_imports(
    raw_dependencies: Iterable[DependencyCandidate],
    project_path: Path,
    config: Optional[Config] = None,
) -> List[DependencyCandidate]:
    local_modules = discover_local_modules(project_path, config)
    by_name = {}

    for raw in raw_dependencies:
        import_name = raw.import_name or raw.name
        distribution = import_to_distribution(import_name, local_modules)
        if not distribution:
            continue

        entry = by_name.setdefault(
            distribution,
            {
                "imports": set(),
                "source_files": set(),
            },
        )
        entry["imports"].add(import_name)
        entry["source_files"].update(raw.source_files)

    candidates: List[DependencyCandidate] = []
    for distribution, data in sorted(by_name.items()):
        imports = sorted(data["imports"])
        candidates.append(
            DependencyCandidate(
                name=distribution,
                language="python",
                import_name=imports[0] if imports else None,
                source_files=sorted(data["source_files"]),
                confidence="high",
                reason="normalized python import",
                metadata={"imports": imports},
            )
        )
    return candidates
