"""
Module for installing Python packages via pip and managing requirements.txt.
"""

import sys
import subprocess
from pathlib import Path
from typing import List, Optional, Dict
from autodep.logger import get_logger

logger = get_logger("installer")

def in_virtualenv() -> bool:
    """
    Check if the current Python interpreter is running in a virtual environment.
    """
    return hasattr(sys, "real_prefix") or (
            hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix
    )

def install_missing_modules(modules: List[str], project_path: Optional[Path] = None) -> bool:
    """
    Install a list of modules using pip.
    """
    if not modules:
        return True

    logger.info(f"📦 Installing {len(modules)} modules...")

    success_count = 0

    # We install one by one to ensure a single failure doesn't stop the whole batch
    # In a production environment, you might want to batch this for speed.
    for module in modules:
        try:
            logger.info(f"Installing {module}...")
            # Use --disable-pip-version-check to reduce noise
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", module, "--disable-pip-version-check"]
            )
            success_count += 1
            logger.info(f"✔ {module} installed.")
        except subprocess.CalledProcessError:
            logger.error(f"❌ Failed to install {module}")

    return success_count == len(modules)

def export_requirements(project_path: Path):
    """
    Freeze current environment to requirements.txt.
    """
    req_file = project_path / "requirements.txt"
    logger.info(f"Updating {req_file}...")
    try:
        with open(req_file, "w") as f:
            subprocess.run(
                [sys.executable, "-m", "pip", "freeze"],
                stdout=f,
                check=True
            )
        logger.info("✅ requirements.txt updated.")
    except Exception as e:
        logger.error(f"Failed to export requirements: {e}")