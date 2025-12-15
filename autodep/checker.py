"""
Module for checking if Python packages are installed in the current environment.
"""

import importlib.util
from typing import Set, List

def is_module_installed(module_name: str) -> bool:
    """
    Check if a module is installed and importable.

    Args:
        module_name: The name of the module to check.

    Returns:
        bool: True if installed, False otherwise.
    """
    # We use find_spec because it's non-intrusive (doesn't actually import the code)
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, AttributeError):
        return False

def get_missing_modules(modules: Set[str]) -> List[str]:
    """
    Identify which modules from a set are missing in the current environment.

    Args:
        modules: Set of module names.

    Returns:
        List[str]: List of missing module names.
    """
    return [m for m in modules if not is_module_installed(m)]