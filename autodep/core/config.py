"""
Configuration management for Autodep.
"""
from typing import List

class Config:
    """
    Holds global configuration and defaults.
    """
    def __init__(self):
        # Global ignore list prevents scanning unrelated heavy directories
        # regardless of the active language adapter.
        self.ignore_patterns: List[str] = [
            ".git",
            ".venv",
            "venv",
            "env",
            "__pycache__",
            "node_modules", # Node.js
            "dist",
            "build",
            ".idea",
            ".vscode",
            "target",       # Rust
            "vendor",       # Go/PHP
            "bin",
            "obj"
        ]

    def get_ignore_patterns(self) -> List[str]:
        """Return the list of directory patterns to ignore during scans."""
        return self.ignore_patterns