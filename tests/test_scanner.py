from __future__ import annotations

import json
from pathlib import Path

import pytest

from autodep.core.config import Config
from autodep.core.models import DEV, OPTIONAL, RUNTIME, TYPING
from autodep.scanner import (
    imports_by_line,
    imports_in_source,
    notebook_cells,
    scan_python_project,
    script_header,
)
from tests.conftest import MakeProject


def scopes(source: str) -> dict[str, str]:
    return {use.module: use.scope for use in imports_in_source(source, "a.py")}


def test_finds_imports_everywhere_in_a_file() -> None:
    source = """
import a1, a2.sub as x
from a3.deep import name
from . import relative
def f():
    import a4
class C:
    async def g(self):
        async with x:
            import a5
        for _ in y:
            import a6
        else:
            import a7
        while z:
            import a8
match x:
    case 1:
        import a9
"""
    assert set(scopes(source)) == {
        "a1", "a2.sub", "a3.deep", "a4", "a5", "a6", "a7", "a8", "a9"
    }  # fmt: skip


def test_scopes() -> None:
    source = """
import plain
if TYPE_CHECKING:
    import only_types
else:
    import not_types
if sys.version_info < (3, 11):
    import backport
if DEBUG:
    import debug
try:
    import fast
except ImportError:
    fast = None
else:
    import after
try:
    import risky
except ValueError:
    pass
module = importlib.import_module("plugin.x")
__import__("not a module")
"""
    assert scopes(source) == {
        "plain": RUNTIME,
        "only_types": TYPING,
        "not_types": RUNTIME,
        "backport": OPTIONAL,
        "debug": RUNTIME,
        "fast": OPTIONAL,
        "after": RUNTIME,
        "risky": RUNTIME,
        "plugin.x": OPTIONAL,
    }


def test_test_folders_are_development_code(make_project: MakeProject) -> None:
    root = make_project(
        {"app.py": "import a", "tests/x.py": "import b", "test_y.py": "import c", "setup.py": ""}
    )
    found = {use.module: use.scope for use in scan_python_project(root).imports}
    assert found == {"a": RUNTIME, "b": DEV, "c": DEV}


def test_syntax_from_a_newer_python_still_gives_imports(make_project: MakeProject) -> None:
    source = '"""\nimport in_docstring\n"""\nlazy import numpy as np\nlazy from flask import Flask\nx = = 1\n'
    root = make_project({"new.py": source})
    result = scan_python_project(root)
    assert {use.module for use in result.imports} == {"numpy", "flask"}
    assert result.parse_error_count == 1


def test_line_fallback_handles_commas() -> None:
    found = imports_by_line("import a, b.c as d\n# import e\nfrom f import (\n", "x.py")
    assert [use.module for use in found] == ["a", "b.c", "f"]


@pytest.mark.parametrize(
    "content",
    [b"def broken(:\n", b"x = 1\0\n", b"\xff\xfe\x00bad", b"# coding: nonsense\n", b"(" * 5000],
)
def test_damaged_files_never_stop_the_scan(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "bad.py").write_bytes(content)
    (tmp_path / "good.py").write_text("import requests", encoding="utf-8")
    result = scan_python_project(tmp_path)
    assert [use.module for use in result.imports] == ["requests"]
    assert result.parse_error_count == 1


def test_other_encodings_are_understood(tmp_path: Path) -> None:
    (tmp_path / "old.py").write_bytes(
        "# coding: latin-1\nimport requests\nx='é'\n".encode("latin-1")
    )
    assert scan_python_project(tmp_path).parse_error_count == 0


def test_notebooks(make_project: MakeProject) -> None:
    cells = [
        {"cell_type": "markdown", "source": "import nothing"},
        {
            "cell_type": "code",
            "source": ["%matplotlib inline\n", "!pip install x\n", "import numpy"],
        },
        {"cell_type": "code", "source": "%%bash\nimport shell"},
        {"cell_type": "code", "source": "%%time\nimport pandas\npandas.read_csv?"},
        {"cell_type": "code", "source": "if x:\n    !ls\nimport scipy"},
        {"cell_type": "code", "source": "def broken(\nimport seaborn"},
    ]
    root = make_project(
        {"n.ipynb": json.dumps({"cells": cells}), "bad.ipynb": "[1", "l.ipynb": "[]"}
    )
    result = scan_python_project(root)
    assert {use.module: use.file for use in result.imports} == {
        "numpy": "n.ipynb#cell2",
        "pandas": "n.ipynb#cell4",
        "scipy": "n.ipynb#cell5",
        "seaborn": "n.ipynb#cell6",
    }


def test_indented_cells_work_like_in_jupyter(make_project: MakeProject) -> None:
    source = (
        "\n    def draw(self):\n        import networkx\n        return networkx\n    %time draw()"
    )
    cells = [{"cell_type": "code", "source": source}]
    result = scan_python_project(make_project({"n.ipynb": json.dumps({"cells": cells})}))
    assert [use.module for use in result.imports] == ["networkx"]
    assert result.issues == []


def test_old_notebook_format() -> None:
    text = json.dumps({"worksheets": [{"cells": [{"cell_type": "code", "input": ["import a"]}]}]})
    assert list(notebook_cells(text)) == [(1, "import a")]


def test_symlinks_out_of_the_project_are_refused(tmp_path: Path) -> None:
    root, outside = tmp_path / "project", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.py").write_text("import escaped", encoding="utf-8")
    try:
        (root / "link.py").symlink_to(outside / "secret.py")
        (root / "folder").symlink_to(outside, target_is_directory=True)
        (root / "loop").symlink_to(root, target_is_directory=True)
        (root / "gone.py").symlink_to(root / "missing")
        (root / "self.py").symlink_to(root / "self.py")
    except OSError:
        pytest.skip("symlinks are not available")
    result = scan_python_project(root)
    assert result.imports == []
    kinds = [issue.kind for issue in result.issues]
    assert kinds.count("symlink_escape") == 2
    assert "symlink_skipped" in kinds
    assert kinds.count("unreadable_file") == 2


def test_symlinks_can_be_skipped_completely(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import a", encoding="utf-8")
    try:
        (tmp_path / "b.py").symlink_to(tmp_path / "a.py")
    except OSError:
        pytest.skip("symlinks are not available")
    result = scan_python_project(tmp_path, Config(symlink_policy="skip"))
    assert result.scanned_files == 1


def test_size_limit(make_project: MakeProject) -> None:
    root = make_project({"large.py": "import huge\n" + "#" * 64})
    result = scan_python_project(root, Config(max_file_size=10))
    assert result.scanned_files == 0
    assert [issue.kind for issue in result.issues] == ["large_file"]


def test_environments_and_caches_are_not_scanned(make_project: MakeProject) -> None:
    root = make_project(
        {
            ".venv/x.py": "import a",
            "node_modules/x.py": "import b",
            "my-env/pyvenv.cfg": "",
            "my-env/lib/x.py": "import c",
            "generated/x.py": "import d",
            "app.py": "import e",
        }
    )
    config = Config(ignore_patterns=[*Config().ignore_patterns, "generated"])
    assert [use.module for use in scan_python_project(root, config).imports] == ["e"]


def test_package_folders_with_generated_sounding_names(make_project: MakeProject) -> None:
    """Poetry has a package called env. Older versions of autodep skipped it silently."""
    root = make_project(
        {
            "src/app/env/__init__.py": "import a",
            "src/app/build/__init__.py": "import b",
            "build/lib/copy.py": "import c",
            "env/lib/x.py": "import d",
        }
    )
    assert {use.module for use in scan_python_project(root).imports} == {"a", "b"}


def test_script_header() -> None:
    text = '#!/usr/bin/env python\n# /// script\n# dependencies = [\n#   "a",\n# ]\n#\n# ///\nimport a\n'
    assert script_header(text) == 'dependencies = [\n  "a",\n]\n\n'
    assert script_header(text.replace("\n", "\r\n")) is not None
    assert script_header("import a\n") is None
    assert script_header("# /// script\n# never closed\n") is None
