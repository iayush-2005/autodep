import pytest

from autodep.core.config import Config
from autodep.scanner import extract_imports_from_directory, scan_python_project


def test_extract_imports(tmp_path):
    sample_file = tmp_path / "sample.py"
    sample_file.write_text("import requests\nimport rich\n", encoding="utf-8")

    imports = extract_imports_from_directory(str(tmp_path))

    assert set(imports) == {"requests", "rich"}


def test_extract_imports_ignores_venv(tmp_path):
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()
    (venv_dir / "lib.py").write_text("import ignored_module", encoding="utf-8")

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "main.py").write_text("import valid_module", encoding="utf-8")

    imports = extract_imports_from_directory(str(tmp_path), ignore_patterns=[".venv"])

    assert "valid_module" in imports
    assert "ignored_module" not in imports


def test_scan_reports_symlink_escape(tmp_path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    external_file = outside / "external.py"
    external_file.write_text("import escaped_dependency\n", encoding="utf-8")

    try:
        (root / "external_link.py").symlink_to(external_file)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    result = scan_python_project(root, Config(project_root=root))

    assert "escaped_dependency" not in result.dependency_names
    assert result.skipped_files == 1
    assert any(issue.kind == "symlink_escape" for issue in result.issues)


def test_scan_skips_large_files(tmp_path):
    source = tmp_path / "large.py"
    source.write_text("import huge_dependency\n" + ("#" * 64), encoding="utf-8")
    config = Config(project_root=tmp_path, max_file_size=10)

    result = scan_python_project(tmp_path, config)

    assert result.scanned_files == 0
    assert result.skipped_files == 1
    assert "huge_dependency" not in result.dependency_names
    assert any(issue.kind == "large_file" for issue in result.issues)


def test_scan_reports_parse_errors(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def broken(:\n", encoding="utf-8")

    result = scan_python_project(tmp_path, Config(project_root=tmp_path))

    assert result.scanned_files == 1
    assert result.parse_error_count == 1
    assert any(issue.path == "bad.py" and issue.kind == "parse_error" for issue in result.issues)
