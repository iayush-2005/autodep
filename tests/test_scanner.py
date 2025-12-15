from autodep.scanner import extract_imports_from_directory

def test_extract_imports(tmp_path):
    """Basic test: Find imports in a simple file."""
    sample_file = tmp_path / "sample.py"
    sample_file.write_text("import requests\nimport rich\n")

    imports = extract_imports_from_directory(str(tmp_path))
    assert set(imports) == {"requests", "rich"}

def test_extract_imports_ignores_venv(tmp_path):
    """Ensure scanner respects ignore patterns."""
    # Create a dummy .venv directory that should be ignored
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()
    (venv_dir / "lib.py").write_text("import ignored_module")

    # Create a valid source directory
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "main.py").write_text("import valid_module")

    # Run scanner with ignore list
    imports = extract_imports_from_directory(str(tmp_path), ignore_patterns=[".venv"])

    assert "valid_module" in imports
    assert "ignored_module" not in imports