"""
Module for scanning Python files to extract import statements.
Updated to support ignore patterns for optimized scanning.
"""

import os
import ast
from pathlib import Path
from typing import Set, Union, List

from autodep.logger import get_logger

logger = get_logger("scanner")


def extract_imports_from_file(filepath: Union[str, Path]) -> Set[str]:
    """
    Extract import statements from a single Python file using AST.
    """
    imports = set()
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            node = ast.parse(f.read(), filename=str(filepath))

        for stmt in ast.walk(node):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imports.add(alias.name)
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.module:
                    imports.add(stmt.module)
    except Exception as e:
        # Debug level logging to avoid clutter on syntax errors in non-critical files
        logger.debug(f"Failed to parse {filepath}: {e}")
    return imports


def extract_imports_from_directory(directory: Union[str, Path], ignore_patterns: List[str] = None) -> Set[str]:
    """
    Recursively scan a directory for .py files and extract imports.

    Args:
        directory: Path to scan.
        ignore_patterns: List of directory names to skip (e.g. '.venv').
    """
    all_imports = set()
    directory_path = Path(directory)

    if ignore_patterns is None:
        ignore_patterns = []

    if not directory_path.is_dir():
        logger.error(f"Directory does not exist: {directory}")
        return all_imports

    logger.info(f"Scanning directory: {directory_path}")

    for root, dirs, files in os.walk(directory_path):
        # IMPORTANT: Modify 'dirs' in-place to prevent os.walk from entering ignored directories.
        # This is a massive performance optimization.
        dirs[:] = [d for d in dirs if d not in ignore_patterns and not d.startswith(".")]

        for file in files:
            if file.endswith(".py"):
                filepath = os.path.join(root, file)
                file_imports = extract_imports_from_file(filepath)
                all_imports.update(file_imports)

    return all_imports