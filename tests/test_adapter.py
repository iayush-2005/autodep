import pytest
from pathlib import Path
from unittest.mock import patch
from autodep.adapters.python_adapter import PythonAdapter

@pytest.fixture
def adapter():
    return PythonAdapter()

def test_detect_python_files(adapter, tmp_path):
    """Should detect project if .py files exist."""
    (tmp_path / "main.py").touch()
    assert adapter.detect(tmp_path) is True

def test_detect_python_config(adapter, tmp_path):
    """Should detect project if pyproject.toml exists."""
    (tmp_path / "pyproject.toml").touch()
    assert adapter.detect(tmp_path) is True

def test_detect_negative(adapter, tmp_path):
    """Should return False if no Python markers exist."""
    (tmp_path / "package.json").touch() # Node.js project
    assert adapter.detect(tmp_path) is False

@patch("autodep.scanner.extract_imports_from_directory")
@patch("autodep.import_utils.filter_and_normalize_imports")
def test_scan_flow(mock_normalize, mock_scan, adapter, tmp_path):
    """Ensure adapter delegates to scanner and utils correctly."""
    # Setup Mocks
    mock_scan.return_value = {"requests", "os"}
    mock_normalize.return_value = {"requests"}

    # Execute
    results = adapter.scan(tmp_path, ignore_patterns=[])

    # Verify delegation
    mock_scan.assert_called_once()
    mock_normalize.assert_called_once_with({"requests", "os"})
    assert results == ["requests"]