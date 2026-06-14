from autodep.import_utils import (
    discover_local_modules,
    filter_and_normalize_imports,
    import_to_distribution,
)


def test_filter_and_normalize():
    raw = ["os", "sys", "numpy.linalg", "collections.defaultdict"]

    cleaned = filter_and_normalize_imports(raw)

    assert set(cleaned) == {"numpy"}


def test_common_import_to_distribution_mappings():
    assert import_to_distribution("PIL") == "Pillow"
    assert import_to_distribution("sklearn") == "scikit-learn"
    assert import_to_distribution("cv2") == "opencv-python"
    assert import_to_distribution("yaml") == "PyYAML"
    assert import_to_distribution("bs4") == "beautifulsoup4"


def test_stdlib_filtering():
    cleaned = filter_and_normalize_imports(["json", "pathlib", "urllib.parse", "requests"])

    assert cleaned == {"requests"}


def test_local_module_detection(tmp_path):
    (tmp_path / "requests.py").write_text("", encoding="utf-8")
    package = tmp_path / "myapp"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")

    assert {"requests", "myapp"}.issubset(discover_local_modules(tmp_path))
    assert filter_and_normalize_imports(["requests", "myapp", "rich"], project_path=tmp_path) == {"rich"}
