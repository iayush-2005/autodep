"""Secure Python AST scanner."""
from __future__ import annotations

import ast
import os
import tokenize
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Union

from autodep.core.config import Config
from autodep.core.ignore import matches_ignore
from autodep.core.models import DependencyCandidate, ScanIssue, ScanResult
from autodep.core.policy import is_relative_to, resolve_root
from autodep.logger import get_logger

logger = get_logger("scanner")

LAST_SCAN_RESULT: Optional[ScanResult] = None


def _display_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _issue(path: Path, root: Path, kind: str, message: str, severity: str = "warning") -> ScanIssue:
    return ScanIssue(path=_display_path(path, root), kind=kind, message=message, severity=severity)


def _extract_imports_from_source(source: str, filename: str) -> Set[str]:
    imports: Set[str] = set()
    tree = ast.parse(source, filename=filename)
    try:
        for stmt in ast.walk(tree):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imports.add(alias.name)
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.level == 0 and stmt.module:
                    imports.add(stmt.module)
    finally:
        del tree
    return imports


def _should_skip_dir(path: Path, root: Path, config: Config, issues: List[ScanIssue]) -> bool:
    if matches_ignore(path, root, config.ignore_patterns):
        return True

    if path.is_symlink():
        try:
            resolved = path.resolve(strict=True)
        except OSError as exc:
            issues.append(_issue(path, root, "broken_symlink", f"Skipped broken symlink: {exc}"))
            return True
        if not is_relative_to(resolved, root):
            issues.append(_issue(path, root, "symlink_escape", f"Skipped symlink escaping project root: {resolved}"))
            return True
        issues.append(_issue(path, root, "symlink_skipped", "Skipped directory symlink to avoid recursive traversal"))
        return True

    return False


def _resolve_scannable_file(path: Path, root: Path, config: Config, result: ScanResult) -> Optional[Path]:
    if matches_ignore(path, root, config.ignore_patterns):
        result.skipped_files += 1
        result.issues.append(_issue(path, root, "ignored_file", "Skipped ignored file"))
        return None

    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        result.skipped_files += 1
        result.issues.append(_issue(path, root, "unreadable_file", f"Skipped unreadable file: {exc}"))
        return None

    if path.is_symlink():
        if config.symlink_policy == "skip":
            result.skipped_files += 1
            result.issues.append(_issue(path, root, "symlink_skipped", "Skipped file symlink by policy"))
            return None
        if not is_relative_to(resolved, root):
            result.skipped_files += 1
            result.issues.append(_issue(path, root, "symlink_escape", f"Skipped symlink escaping project root: {resolved}"))
            return None

    if not is_relative_to(resolved, root):
        result.skipped_files += 1
        result.issues.append(_issue(path, root, "path_escape", f"Skipped file outside project root: {resolved}"))
        return None

    try:
        size = resolved.stat().st_size
    except OSError as exc:
        result.skipped_files += 1
        result.issues.append(_issue(path, root, "unreadable_file", f"Skipped unreadable file: {exc}"))
        return None

    if size > config.max_file_size:
        result.skipped_files += 1
        result.issues.append(
            _issue(
                path,
                root,
                "large_file",
                f"Skipped file larger than configured max_file_size ({config.max_file_size} bytes)",
            )
        )
        return None

    return resolved


def scan_python_project(project_path: Union[str, Path], config: Optional[Config] = None) -> ScanResult:
    """Scan Python files without executing project code."""
    root = resolve_root(Path(project_path))
    active_config = config or Config(project_root=root)
    active_config.project_root = root

    result = ScanResult(root=str(root))
    imports_by_name: Dict[str, Set[str]] = {}

    for current_root, dirs, files in os.walk(str(root), followlinks=False):
        current_path = Path(current_root)
        dirs[:] = [
            dirname
            for dirname in dirs
            if not _should_skip_dir(current_path / dirname, root, active_config, result.issues)
        ]

        for filename in files:
            if not filename.endswith(".py"):
                continue

            source_path = current_path / filename
            resolved = _resolve_scannable_file(source_path, root, active_config, result)
            if resolved is None:
                continue

            result.scanned_files += 1
            try:
                with tokenize.open(str(resolved)) as handle:
                    source = handle.read()
                file_imports = _extract_imports_from_source(source, str(source_path))
            except SyntaxError as exc:
                result.issues.append(_issue(source_path, root, "parse_error", str(exc)))
                continue
            except (UnicodeDecodeError, OSError, tokenize.TokenError) as exc:
                result.issues.append(_issue(source_path, root, "parse_error", f"Failed to parse file: {exc}"))
                continue

            display = _display_path(source_path, root)
            for import_name in file_imports:
                imports_by_name.setdefault(import_name, set()).add(display)

    result.dependencies = [
        DependencyCandidate(
            name=import_name,
            language="python",
            import_name=import_name,
            source_files=sorted(source_files),
            reason="python import",
        )
        for import_name, source_files in sorted(imports_by_name.items())
    ]
    return result


def extract_imports_from_file(filepath: Union[str, Path]) -> Set[str]:
    """Compatibility wrapper; use scan_python_project() for diagnostics."""
    path = Path(filepath)
    try:
        with tokenize.open(str(path.resolve(strict=True))) as handle:
            return _extract_imports_from_source(handle.read(), str(path))
    except Exception as exc:
        logger.debug("Failed to parse %s: %s", filepath, exc)
        return set()


def extract_imports_from_directory(directory: Union[str, Path], ignore_patterns: Optional[List[str]] = None) -> Set[str]:
    """Compatibility wrapper returning only raw import names."""
    global LAST_SCAN_RESULT

    root = Path(directory).resolve()
    config = Config(project_root=root)
    if ignore_patterns is not None:
        config.ignore_patterns = list(ignore_patterns)

    LAST_SCAN_RESULT = scan_python_project(root, config)
    return {candidate.import_name or candidate.name for candidate in LAST_SCAN_RESULT.dependencies}


def get_last_scan_result() -> Optional[ScanResult]:
    return LAST_SCAN_RESULT
