from __future__ import annotations

import pytest

from autodep.core.models import DEV, RUNTIME
from autodep.declared import parse_requirement, read_declarations, read_script_header
from tests.conftest import MakeProject


@pytest.mark.parametrize(
    ("text", "name", "requirement", "conditional"),
    [
        ("requests", "requests", "requests", False),
        ("flask[async, dotenv] >= 3 , < 4", "flask", "flask[async,dotenv]>=3,<4", False),
        ("tomli==2.*; python_version < '3.11'", "tomli", "tomli==2.*", True),
        ("pkg @ https://example.com/x.whl", "pkg", None, False),
        ("pkg @ git+ssh://host/x", "pkg", None, False),
        ("pkg (>=1.0)", "pkg", None, False),
    ],
)
def test_requirement(text: str, name: str, requirement: str | None, conditional: bool) -> None:
    item = parse_requirement(text, "f")
    assert item is not None
    assert (item.name, item.requirement, item.conditional) == (name, requirement, conditional)
    assert bool(item.manual) == (requirement is None)


def test_not_a_requirement() -> None:
    assert parse_requirement("./folder", "f") is None
    assert parse_requirement("", "f") is None


def test_pyproject(make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": """
[project]
name = "demo"
dependencies = [
  "requests>=2",
]
[project.optional-dependencies]
pdf = ["reportlab"]
dev = ["black"]
[dependency-groups]
test = ["pytest", {include-group = "lint"}]
lint = ["ruff"]
[tool.uv]
dev-dependencies = ["mypy"]
"""
        }
    )
    found = read_declarations(root)
    assert {item.name: item.group for item in found.items} == {
        "requests": RUNTIME,
        "reportlab": "extra:pdf",
        "black": DEV,
        "pytest": DEV,
        "ruff": DEV,
        "mypy": DEV,
    }
    assert found.items[0].line == 5
    assert found.project_name == "demo"


def test_requirements_files(make_project: MakeProject) -> None:
    root = make_project(
        {
            "requirements.txt": "# note\n-r base/common.txt\n-r ../../outside.txt\n-e .\n"
            "requests \\\n  --hash=sha256:abc\nflask#egg\nrich # pretty\n--index-url https://x\n",
            "base/common.txt": "numpy\n-r ../requirements.txt\n",
            "requirements-dev.txt": "pytest\n",
            "requirements/docs.txt": "sphinx\n",
        }
    )
    found = {item.name: item for item in read_declarations(root).items}
    assert set(found) == {"numpy", "requests", "rich", "pytest", "sphinx", "flask"}
    assert found["requests"].line == 5
    assert found["requests"].requirement == "requests"
    assert found["requests"].locked
    assert found["pytest"].group == found["sphinx"].group == DEV
    assert found["numpy"].file == "base/common.txt"


def test_requirements_written_by_powershell(make_project: MakeProject) -> None:
    root = make_project({"app.py": ""})
    (root / "requirements.txt").write_bytes("requests==2.0\r\n".encode("utf-16"))
    assert [item.requirement for item in read_declarations(root).items] == ["requests==2.0"]


def test_poetry_and_pipenv_versions_are_left_alone(make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": "[tool.poetry.dependencies]\npython = '^3.11'\nrequests = '^2'\n"
            "[tool.poetry.group.dev.dependencies]\npytest = '*'\n",
            "Pipfile": "[packages]\nflask = '*'\n[dev-packages]\nblack = '*'\n",
        }
    )
    found = {item.name: item for item in read_declarations(root).items}
    assert set(found) == {"requests", "pytest", "flask", "black"}
    assert all(item.requirement is None and item.manual for item in found.values())
    assert found["pytest"].group == found["black"].group == DEV


def test_setup_files_are_read_but_never_run(make_project: MakeProject) -> None:
    root = make_project(
        {
            "setup.py": "raise SystemExit('executed!')\nsetup(install_requires=['requests>=2'])",
            "setup.cfg": "[options]\ninstall_requires =\n    flask\n[options.extras_require]\ntest = pytest\n",
        }
    )
    found = {item.name: item.group for item in read_declarations(root).items}
    assert found == {"requests": RUNTIME, "flask": RUNTIME, "pytest": DEV}


def test_things_that_cannot_be_read_are_reported(make_project: MakeProject) -> None:
    root = make_project(
        {
            "setup.py": "setup(install_requires=load())",
            "setup.cfg": "no section",
            "Pipfile": "= bad",
            "pyproject.toml": "[project]\nname='x'\ndynamic=['dependencies']\n",
        }
    )
    assert set(read_declarations(root).incomplete) == {
        "setup.py", "setup.cfg", "Pipfile", "pyproject.toml"
    }  # fmt: skip
    (root / "setup.py").write_text("def (", encoding="utf-8")
    (root / "pyproject.toml").write_text("= bad", encoding="utf-8")
    assert "setup.py" in read_declarations(root).incomplete


def test_dynamic_dependencies_from_a_file(make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": "[project]\nname='x'\ndynamic=['dependencies']\n"
            "[tool.setuptools.dynamic]\ndependencies = {file = ['deps.txt']}\n",
            "deps.txt": "requests\n",
        }
    )
    found = read_declarations(root)
    assert [item.name for item in found.items] == ["requests"]
    assert not found.incomplete


def test_script_header() -> None:
    items, problem = read_script_header('dependencies = ["requests<3"]', "s.py")
    assert [item.requirement for item in items] == ["requests<3"]
    assert not problem
    assert read_script_header("= bad", "s.py")[1]
