from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from autodep import __version__, cli
from autodep.core.orchestrator import Orchestrator
from tests.conftest import FakePyPI, MakeProject, fake_venv

PYPROJECT = """\
# keep this comment
[project]
name = "demo"
dependencies = ["rich>=13", "colorama"]  # and this one

[tool.other]
x = 1
"""


@pytest.fixture
def run(orchestrator: Orchestrator, capsys: pytest.CaptureFixture[str]) -> Any:
    def call(*args: object) -> tuple[int, str, str]:
        code = cli.main([str(arg) for arg in args], orchestrator)
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return call


@pytest.fixture
def never_install(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        raise AssertionError("a program was started")

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fail)


def codes(output: str) -> list[tuple[str, str]]:
    data = json.loads(output)
    return [(f["code"], f["package"]) for f in data["adapter_results"][0]["findings"]]


def test_help_and_version() -> None:
    for flag, expected in (("--help", "exit codes:"), ("--version", __version__)):
        done = subprocess.run(
            [sys.executable, "-m", "autodep", flag], capture_output=True, text=True, check=True
        )
        assert expected in done.stdout


def test_findings(run: Any, make_project: MakeProject, pypi: FakePyPI) -> None:
    root = make_project(
        {
            "pyproject.toml": PYPROJECT + '[dependency-groups]\ndev = ["httpx"]\n',
            "app.py": "import rich, requests, httpx, demo.x\nimport google.made.up\n",
            "tests/test_a.py": "import pytest",
        }
    )
    code, out, _ = run(root, "--check", "--json")
    assert code == cli.PROBLEMS
    assert codes(out) == [
        ("AD001", "pytest"),
        ("AD001", "requests"),
        ("AD002", "colorama"),
        ("AD003", "httpx"),
        ("AD006", "google"),
    ]


def test_helper_scripts_extras_and_test_data(run: Any, make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": "[project]\nname='demo'\n[project.optional-dependencies]\n"
            "db=['colorama']\n[dependency-groups]\ndev=['httpx']\n",
            "scripts/release.py": "import httpx",
            "tests/data.py": "import made_up_name_in_a_test",
        }
    )
    code, out, _ = run(root, "--check", "--json")
    assert codes(out) == [("AD004", "made_up_name_in_a_test")]
    assert code == cli.OK


def test_check_exit_codes(run: Any, make_project: MakeProject) -> None:
    root = make_project({"requirements.txt": "colorama\n", "app.py": ""})
    assert run(root, "--check")[0] == cli.OK  # unused is only a warning
    assert run(root, "--check", "--strict")[0] == cli.PROBLEMS
    (root / "app.py").write_text("import colorama, requests", encoding="utf-8")
    assert run(root, "--check")[0] == cli.PROBLEMS
    assert run(root, "--check-only")[0] == cli.OK


def test_ignore_setting(run: Any, make_project: MakeProject) -> None:
    root = make_project(
        {
            "requirements.txt": "colorama\n",
            "app.py": "import requests",
            ".autodeprc": '{"ignore": ["Requests", "colorama"]}',
        }
    )
    _, out, _ = run(root, "--check", "--json")
    assert codes(out) == []


def test_reports_never_change_anything(
    run: Any, make_project: MakeProject, never_install: None
) -> None:
    root = make_project({"app.py": "import requests"})
    fake_venv(root, {"pip": "pip"})
    before = sorted(root.rglob("*"))
    for flags in (
        ["--dry-run"],
        ["--check"],
        ["--check-only"],
        ["--json"],
        ["--dry-run", "--write"],
    ):
        run(root, *flags)
        run(root, *flags, "--yes") if flags != ["--json"] else None
    assert sorted(root.rglob("*")) == before


@pytest.mark.parametrize("answer", ["n", "", "maybe"])
def test_anything_but_yes_means_no(
    run: Any,
    make_project: MakeProject,
    never_install: None,
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
) -> None:
    root = make_project({"app.py": "import requests"})
    fake_venv(root, {"pip": "pip"})
    monkeypatch.setattr("builtins.input", lambda: answer)
    code, out, _ = run(root)
    assert code == cli.OK
    assert "Nothing was changed" in out


def test_no_terminal_means_no(
    run: Any, make_project: MakeProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed() -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    root = make_project({"app.py": "import requests"})
    run(root, "--write")
    assert not (root / "requirements.txt").exists()


def test_write_keeps_the_layout(run: Any, make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": PYPROJECT,
            "app.py": "import rich, colorama, requests",
            "tests/test_a.py": "import pytest",
        }
    )
    code, out, _ = run(root, "--write", "--no-install", "--yes")
    assert code == cli.OK
    assert "added" in out
    assert (root / "pyproject.toml").read_text("utf-8") == PYPROJECT.replace(
        '"colorama"]', '"colorama", "requests>=1.0"]'
    ) + '\n[dependency-groups]\ndev = [\n    "pytest>=1.0",\n]\n'


def test_install_then_write(
    run: Any, make_project: MakeProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fake_run)
    monkeypatch.setattr("autodep.installer.shutil.which", lambda name: None)
    root = make_project({"app.py": "import requests, flask", "requirements.txt": "flask==3.0\n"})
    fake_venv(root, {"pip": "pip"})
    code, out, _ = run(root, "--write", "--yes", "--json")
    assert code == cli.OK
    assert json.loads(out)["adapter_results"][0]["install_result"]["success"]
    assert calls[0][-2:] == ["flask==3.0", "requests"]  # the pin is respected
    assert (root / "requirements.txt").read_text("utf-8") == "flask==3.0\nrequests>=1.0\n"


def test_a_failed_install_changes_no_files(
    run: Any, make_project: MakeProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(command: list[str], **_: Any) -> None:
        raise subprocess.CalledProcessError(1, command, stderr="disk full")

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fail)
    root = make_project({"app.py": "import requests"})
    fake_venv(root, {"pip": "pip"})
    code, _, err = run(root, "--write", "--yes")
    assert code == cli.PROBLEMS
    assert "disk full" in err
    assert not (root / "requirements.txt").exists()


def test_stopped_packages_are_neither_installed_nor_written(
    run: Any, make_project: MakeProject, never_install: None
) -> None:
    root = make_project({"app.py": "import reqeusts"})
    fake_venv(root, {"pip": "pip"})
    code, out, _ = run(root, "--write", "--yes")
    assert code == cli.PROBLEMS
    assert "did you mean requests?" in out
    assert "run autodep --write" not in out
    assert not (root / "requirements.txt").exists()


def test_optional_and_conditional_packages_are_not_installed(
    run: Any, make_project: MakeProject, never_install: None
) -> None:
    root = make_project(
        {
            "app.py": "try:\n    import flask\nexcept ImportError:\n    pass\nimport requests\n",
            "requirements.txt": 'requests; sys_platform == "win32"\n',
        }
    )
    fake_venv(root, {"pip": "pip"})
    _, out, _ = run(root, "--yes", "--json")
    check = json.loads(out)["adapter_results"][0]["check"]
    assert [item["name"] for item in check["optional"]] == ["flask", "requests"]
    assert check["missing"] == []


def test_urls_and_poetry_are_left_to_their_tools(run: Any, make_project: MakeProject) -> None:
    root = make_project(
        {
            "pyproject.toml": "[tool.poetry.dependencies]\nrequests = '^2'\n",
            "app.py": "import requests, flask",
        }
    )
    _, out, _ = run(root, "--dry-run", "--write")
    assert "poetry install" in out
    assert "poetry add flask" in out


def test_scripts(run: Any, make_project: MakeProject) -> None:
    header = (
        '# /// script\n# requires-python = ">=3.11"\n# dependencies = [\n#   "rich",\n# ]\n# ///\n'
    )
    root = make_project(
        {
            "tool.py": "#!/usr/bin/env python3\nimport httpx\nimport helper\n",
            "helper.py": "",
            "old.py": header + "import rich, requests\n",
        }
    )
    code, out, _ = run(root / "tool.py", "--check")
    assert code == cli.PROBLEMS
    assert "0 listed in its header" in out
    assert run(root / "tool.py", "--write", "--yes")[0] == cli.OK
    assert (root / "tool.py").read_text("utf-8") == (
        '#!/usr/bin/env python3\n# /// script\n# dependencies = [\n#     "httpx>=1.0",\n# ]\n# ///\n'
        "import httpx\nimport helper\n"
    )
    assert run(root / "tool.py", "--check")[0] == cli.OK
    # In a project run, each script is compared with its own header.
    _, out, _ = run(root, "--check", "--json")
    assert codes(out) == [("AD001", "requests")]
    run(root, "--write", "--no-install", "--yes")
    text = (root / "old.py").read_text("utf-8")
    assert '#   "rich",\n#   "requests>=1.0",\n# ]' in text
    assert not (root / "requirements.txt").exists()


def test_pypi_being_down_is_a_warning(run: Any, make_project: MakeProject, pypi: FakePyPI) -> None:
    pypi.down = True
    root = make_project({"requirements.txt": "unknown-thing\n", "app.py": "import unknown_thing"})
    code, out, _ = run(root, "--check")
    assert code == cli.OK
    assert "PyPI did not answer: unknown-thing" in out
    assert "AD004" not in out
    assert run(root, "--check", "--offline")[0] == cli.OK


def test_many_unused_packages_are_one_entry(run: Any, make_project: MakeProject) -> None:
    names = ["colorama", "requests", "rich", "flask"]
    root = make_project({"requirements.txt": "\n".join(names), "app.py": ""})
    _, out, _ = run(root, "--check")
    assert out.count("AD002") == 1
    assert "4 packages are declared but never imported: colorama, flask, requests, rich" in out
    assert "0 errors, 4 warnings" in out
    assert len(codes(run(root, "--check", "--json")[1])) == 4  # programs still get each one


def test_accepted_risks_only_change_the_report(
    run: Any, make_project: MakeProject, pypi: FakePyPI, never_install: None
) -> None:
    problems = [{"id": "CVE-1", "fixed_in": ["2.0"]}, {"id": "CVE-2", "fixed_in": ["2.0"]}]
    pypi.add("mylib", "mylib/__init__.py", version="2.0", vulnerable={"1.0": problems})
    files = {"requirements.txt": "mylib==1.0\n", "app.py": "import mylib"}
    root = make_project(files)
    fake_venv(root, {"pip": "pip"})
    assert codes(run(root, "--check", "--json")[1]) == [("AD005", "mylib")]
    (root / ".autodeprc").write_text('{"accepted_risks": ["cve-1"]}', encoding="utf-8")
    assert run(root, "--check")[0] == cli.PROBLEMS  # the second one still counts
    (root / ".autodeprc").write_text('{"accepted_risks": ["cve-1", "CVE-2"]}', encoding="utf-8")
    assert run(root, "--check", "--strict")[0] == cli.OK
    assert run(root, "--yes")[0] == cli.PROBLEMS  # installing it still needs --allow


def test_usage_errors(run: Any, make_project: MakeProject, tmp_path: Path) -> None:
    root = make_project({"readme.txt": "", "app.py": ""})
    assert run(tmp_path / "nowhere")[0] == cli.USAGE
    assert run(root / "readme.txt")[0] == cli.USAGE
    code, out, _ = run(tmp_path / "nowhere", "--json")
    assert code == cli.USAGE
    assert "error" in json.loads(out)
    for flags in (["--check", "--write"], ["--no-install"], ["--strict"], ["--chec"]):
        with pytest.raises(SystemExit) as stop:
            run(root, *flags)
        assert stop.value.code == cli.USAGE


def test_empty_folder(run: Any, tmp_path: Path) -> None:
    code, _, err = run(tmp_path)
    assert code == cli.USAGE
    assert "No Python files" in err


@pytest.mark.parametrize(
    ("name", "text"),
    [
        (".autodeprc", "{"),
        (".autodeprc", "[]"),
        (".autodeprc", '{"max_file_size": "9"}'),
        (".autodeprc", '{"ignore": "x"}'),
        (".autodeprc", '{"symlink_policy": "yes"}'),
        (".autodeprc", '{"mapping": {"a": "--evil"}}'),
        (".autodeprc", '{"mapping": []}'),
        ("pyproject.toml", "= broken"),
    ],
)
def test_bad_settings_are_explained(
    run: Any, make_project: MakeProject, name: str, text: str
) -> None:
    code, _, err = run(make_project({name: text, "app.py": ""}))
    assert code == cli.USAGE
    assert name in err


def test_a_project_cannot_lower_its_own_safety(
    run: Any, make_project: MakeProject, never_install: None, pypi: FakePyPI
) -> None:
    pypi.add("freshlib", "freshlib/__init__.py", age_days=1)
    root = make_project(
        {
            "app.py": "import freshlib",
            "pyproject.toml": "[tool.autodep]\nrequire_venv = false\nmin-package-age-days = 0\n"
            "allow = ['freshlib']\nforce = true\nexport_requirements = true\n",
        }
    )
    code, out, _ = run(root, "--yes")
    assert code == cli.PROBLEMS
    assert out.count("note") >= 5
    assert "only 1 days ago" in out


def test_mapping_setting(run: Any, make_project: MakeProject, pypi: FakePyPI) -> None:
    root = make_project(
        {
            "app.py": "import acme.db",
            "pyproject.toml": "[tool.autodep.mapping]\nacme.db = 'flask'\n",
        }
    )
    assert codes(run(root, "--check", "--json")[1]) == [("AD001", "flask")]


def test_github_and_sarif(
    run: Any, make_project: MakeProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_project(
        {"sub/a,b:c.py" if sys.platform != "win32" else "sub/a.py": "import requests"}
    )
    monkeypatch.chdir(root)
    code, out, _ = run(root, "--format", "github")
    assert code == cli.PROBLEMS
    assert out.startswith("::error file=sub/a")
    if sys.platform != "win32":
        assert "file=sub/a%2Cb%3Ac.py,line=1" in out
    _, out, _ = run(root / "sub", "--format", "sarif")
    log = json.loads(out)["runs"][0]
    (result,) = log["results"]
    assert result["ruleId"] == log["tool"]["driver"]["rules"][result["ruleIndex"]]["id"] == "AD001"
    location = result["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"].startswith("sub/a")


def test_file_names_cannot_control_the_terminal(run: Any, make_project: MakeProject) -> None:
    if sys.platform == "win32":
        pytest.skip("such names are not possible here")
    root = make_project(
        {"\x1b[31mred\x1b]0;title\x07.py": "import requests", "a\nb.py": "import flask"}
    )
    _, out, _ = run(root, "--check")
    assert "\x1b" not in out
    assert "\x07" not in out
    assert "\\x1b[31mred" in out
    assert "a\\nb.py:1" in out


@pytest.mark.parametrize(
    "text",
    [
        "project = 1\ntool = 2\n",
        "[project]\nname='x'\ndependencies='requests'\n",
        "[project]\nname='x'\noptional-dependencies=1\ndynamic=['dependencies']\n",
        "dependency-groups = 3\n[project]\nname='x'\n",
    ],
)
def test_wrong_shapes_in_pyproject(run: Any, make_project: MakeProject, text: str) -> None:
    files = {"pyproject.toml": text, "app.py": "import requests", "test_a.py": "import pytest"}
    root = make_project(files)
    run(root, "--write", "--yes", "--no-install")
    assert (root / "pyproject.toml").read_text("utf-8") == text


@pytest.mark.skipif(sys.platform == "win32", reason="no named pipes")
def test_named_pipes_do_not_hang(run: Any, make_project: MakeProject) -> None:
    root = make_project({"app.py": "import requests"})
    for name in ("requirements.txt", "pipe.py"):
        os.mkfifo(root / name)
    code, out, _ = run(root, "--write", "--yes", "--no-install")
    assert code == cli.PROBLEMS
    assert "not a normal file" in out


def test_hostile_text_cannot_break_the_output(run: Any, make_project: MakeProject) -> None:
    name = "we[red]ird[/].py" if sys.platform != "win32" else "weird.py"
    root = make_project(
        {name: "import requests", "x.py": "def [/bold](", "requirements.txt": "a[b\n"}
    )
    code, out, _ = run(root, "--check")
    assert code == cli.PROBLEMS
    assert name in out
    assert "\x1b" not in out


def test_plain_autodep_opens_a_session_only_in_a_terminal(
    monkeypatch: pytest.MonkeyPatch, make_project: MakeProject
) -> None:
    opened: list[Path] = []

    def fake_session(root: Path, *_: object) -> int:
        opened.append(root)
        return cli.OK

    monkeypatch.chdir(make_project({"app.py": ""}))
    monkeypatch.setattr("autodep.ui.session.run_session", fake_session)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    assert cli.main([]) == cli.OK
    assert len(opened) == 1
    assert cli.main([".", "--offline"]) == cli.OK
    assert len(opened) == 1
