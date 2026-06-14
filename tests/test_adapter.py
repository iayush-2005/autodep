import pytest

from autodep.adapters.python_adapter import PythonAdapter
from autodep.core.config import Config
from autodep.core.models import ScanResult


@pytest.fixture
def adapter():
    return PythonAdapter()


def test_detect_python_files(adapter, tmp_path):
    (tmp_path / "main.py").touch()

    assert adapter.detect(tmp_path, Config(project_root=tmp_path)) is True


def test_detect_python_config(adapter, tmp_path):
    (tmp_path / "pyproject.toml").touch()

    assert adapter.detect(tmp_path, Config(project_root=tmp_path)) is True


def test_detect_negative(adapter, tmp_path):
    (tmp_path / "package.json").touch()

    assert adapter.detect(tmp_path, Config(project_root=tmp_path)) is False


def test_adapter_scan_returns_normalized_result(adapter, tmp_path):
    (tmp_path / "main.py").write_text("import os\nimport PIL\nimport local_mod\n", encoding="utf-8")
    (tmp_path / "local_mod.py").write_text("", encoding="utf-8")

    result = adapter.scan(tmp_path, Config(project_root=tmp_path))

    assert isinstance(result, ScanResult)
    assert result.dependency_names == ["Pillow"]
    assert result.scanned_files == 2
