"""
Utility functions for normalizing and filtering Python imports.
"""

import sys
from typing import Set

# Standard library modules to ignore
BUILTIN_MODULES = frozenset(sys.builtin_module_names)

# Common mappings from import name to package name
# e.g. "import PIL" requires "pip install Pillow"
PACKAGE_MAPPINGS = {
    "PIL": "Pillow",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "dotenv": "python-dotenv",
    "google.protobuf": "protobuf",
}

def normalize_module_name(module: str) -> str:
    """
    Normalize import names (e.g., 'sklearn' -> 'scikit-learn').
    """
    # 1. Strip submodules (e.g. 'os.path' -> 'os')
    top_level = module.split('.')[0]

    # 2. Check mappings
    return PACKAGE_MAPPINGS.get(top_level, top_level)

def is_valid_module(module: str) -> bool:
    """
    Filter out builtins, private modules, and empty strings.
    """
    if not module:
        return False
    if module.startswith('_'):
        return False
    if module in BUILTIN_MODULES:
        return False
    # Heuristic: Filter out common stdlib modules that aren't in sys.builtin_module_names
    # (A robust solution would use stdlib-list package, but this keeps deps low)
    COMMON_STD_LIB = {'os', 'sys', 're', 'json', 'math', 'datetime', 'time', 'random',
                      'subprocess', 'pathlib', 'typing', 'collections', 'itertools'}
    if module in COMMON_STD_LIB:
        return False
    return True

def filter_and_normalize_imports(imports: Set[str]) -> Set[str]:
    """
    Clean raw imports: remove stdlib, normalize names.
    """
    cleaned = set()
    for imp in imports:
        norm = normalize_module_name(imp)
        if is_valid_module(norm):
            cleaned.add(norm)
    return cleaned