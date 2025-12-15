import subprocess
import sys
from pathlib import Path

def test_autodep_cli_help():
    """Ensure the CLI runs and shows help message."""
    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", "--help"],
        capture_output=True,
        text=True
    )
    assert result.returncode == 0
    # Check for "usage:" generally to be safe, or allow both names
    assert "usage:" in result.stdout
    assert "Autodep: Multi-language dependency manager" in result.stdout

def test_autodep_cli_version_check():
    """Ensure the CLI can be invoked via the module directly."""
    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", "--help"],
        capture_output=True,
        text=True
    )
    assert result.returncode == 0