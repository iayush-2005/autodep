"""
Core Interface for Autodep Language Adapters.
"""
from abc import ABC, abstractmethod
from typing import List, Tuple
from pathlib import Path

class BaseAdapter(ABC):
    """
    Abstract Base Class for Language Adapters.

    Any supported language (Python, Node, Rust, etc.) must implement
    this interface to work with the Autodep CLI.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the display name of the language (e.g., 'Python', 'Node.js')."""
        pass

    @abstractmethod
    def detect(self, project_path: Path) -> bool:
        """
        Determine if the project at 'project_path' uses this language.
        Should look for specific markers (e.g., .py files, package.json).
        """
        pass

    @abstractmethod
    def scan(self, project_path: Path, ignore_patterns: List[str]) -> List[str]:
        """
        Scan the project for dependencies.

        Args:
            project_path: Root directory to scan.
            ignore_patterns: List of directory names to skip (e.g., node_modules).

        Returns:
            List[str]: A list of raw dependency names found in source code.
        """
        pass

    @abstractmethod
    def check(self, dependencies: List[str]) -> Tuple[List[str], List[str]]:
        """
        Compare found dependencies against the current environment.

        Returns:
            Tuple: (installed_dependencies, missing_dependencies)
        """
        pass

    @abstractmethod
    def install(self, missing_deps: List[str], project_path: Path = None) -> bool:
        """
        Install the missing dependencies into the environment.

        Returns:
            bool: True if installation was successful.
        """
        pass