#!/usr/bin/env python3
"""
Launcher script for autodep.
Useful for double-clicking or running without installing the package.
"""
import sys
import os
from pathlib import Path

# Ensure the current directory is in python path
sys.path.insert(0, str(Path(__file__).parent))

from autodep.cli import main

if __name__ == "__main__":
    sys.exit(main())