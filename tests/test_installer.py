from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from autodep import installer
from autodep.core import policy
from autodep.core.config import Config
from autodep.core.models import InstallPlan
from autodep.core.validation import split_valid_dependencies, validate_dependency_spec
from autodep.environment import from_venv
from tests.conftest import fake_venv

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX layout")


@pytest.fixture(autouse=True)
def _no_uv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("autodep.installer.shutil.which", lambda name: None)


def test_only_plain_names_pass() -> None:
    good = ["requests", "scikit-learn", "zope.interface"]
    bad = [
        "-r", "-e", "--index-url=x", "git+https://example.com/p.git", "https://example.com/p.whl",
        "../local", "pkg;echo bad", "pkg && echo", "$(x)", "`x`", "a\nb", " a", "", "a|b", "C:\\x",
        "requests==2.0", "requests[security]",
    ]  # fmt: skip
    accepted, rejected = split_valid_dependencies([*good, *bad])
    assert accepted == good
    assert set(rejected) == set(bad)


def test_declared_versions_pass_only_when_allowed() -> None:
    for spec in ["requests==2.0", "a[b,c]>=1,<2", "a~=1.4.2", "a!=1.*", "a==1.0+cu121"]:
        assert not validate_dependency_spec(spec)[0]
        assert validate_dependency_spec(spec, allow_versions=True)[0]
    for spec in ["a==1 --index-url x", "a==1;b", "a @ https://x", "a==-r", "-a==1", "a==1\n"]:
        assert not validate_dependency_spec(spec, allow_versions=True)[0], spec


def test_no_environment_means_no_install(tmp_path: Path) -> None:
    plan = installer.build_install_plan(["requests"], tmp_path, Config())
    assert not plan.allowed
    assert plan.commands == []
    assert "--create-venv" in plan.reason


@posix_only
def test_plan_with_pip(tmp_path: Path) -> None:
    venv = fake_venv(tmp_path, {"pip": "pip"})
    plan = installer.build_install_plan(["requests", "flask==3"], tmp_path, Config())
    assert plan.commands == [
        [str(venv / "bin/python"), "-I", "-m", "pip", "install", "--disable-pip-version-check",
         "--only-binary", ":all:", "requests", "flask==3"]
    ]  # fmt: skip


@posix_only
def test_plan_with_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("autodep.installer.shutil.which", lambda name: "/usr/bin/uv")
    venv = fake_venv(tmp_path, {})
    config = Config(allow_sdist=True, cooldown_days=7)
    (command,) = installer.build_install_plan(["requests"], tmp_path, config).commands
    assert command[:5] == ["/usr/bin/uv", "pip", "install", "--python", str(venv / "bin/python")]
    assert "--only-binary" not in command
    assert "--exclude-newer" in command


def test_uv_inside_the_project_is_not_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("autodep.installer.shutil.which", lambda name: str(tmp_path / "uv"))
    assert installer.find_uv(tmp_path) is None


def test_creating_the_environment_is_part_of_the_plan(tmp_path: Path) -> None:
    plan = installer.build_install_plan(["requests"], tmp_path, Config(create_venv=True))
    assert plan.allowed
    assert plan.commands[0] == [sys.executable, "-I", "-m", "venv", str(tmp_path / ".venv")]
    assert len(plan.commands) == 2
    assert not (tmp_path / ".venv").exists()


@posix_only
def test_refusals(tmp_path: Path) -> None:
    config = Config(installer="uv")
    assert "uv is not installed" in installer.build_install_plan(["a"], tmp_path, config).reason
    fake_venv(tmp_path, {})
    assert "no pip" in installer.build_install_plan(["a"], tmp_path, Config()).reason
    assert "rejected" in installer.build_install_plan(["-r x"], tmp_path, Config()).reason
    blocked = installer.build_install_plan([], tmp_path, Config(), blocked={"x": "bad"})
    assert not blocked.allowed
    assert installer.build_install_plan([], tmp_path, Config()).allowed


@posix_only
def test_cooldown_needs_a_new_pip(tmp_path: Path) -> None:
    venv = fake_venv(tmp_path, {"pip": "pip"})
    config = Config(cooldown_days=7)
    assert (
        "--uploaded-prior-to" in installer.build_install_plan(["a"], tmp_path, config).commands[0]
    )
    metadata = next(venv.rglob("pip-1.0.dist-info/METADATA"))
    metadata.write_text("Name: pip\nVersion: 25.3\n", encoding="utf-8")
    plan = installer.build_install_plan(["a"], tmp_path, config)
    assert not plan.allowed
    assert "pip 26" in plan.reason


@posix_only
def test_a_python_program_inside_the_project_is_never_started(tmp_path: Path) -> None:
    venv = fake_venv(tmp_path, {"pip": "pip"})
    python = venv / "bin/python"
    python.unlink()
    python.write_text("#!/bin/sh\ntouch hacked\n", encoding="utf-8")
    plan = installer.build_install_plan(["requests"], tmp_path, Config())
    assert not plan.allowed
    assert "its own Python program" in plan.reason


@posix_only
def test_force(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    active = fake_venv(tmp_path / "other", {})
    monkeypatch.setenv("VIRTUAL_ENV", str(active))
    plan = installer.build_install_plan(["a"], tmp_path, Config(force=True))
    assert plan.interpreter == str(active / "bin/python")
    assert plan.target == str(active)
    monkeypatch.delenv("VIRTUAL_ENV")
    # Never resolve the link: that would install into the system Python instead.
    assert policy.forced_interpreter() == Path(sys.executable)
    monkeypatch.setattr(policy, "_is_tool_install", lambda: True)
    assert "activated" in installer.build_install_plan(["a"], tmp_path, Config(force=True)).reason


def test_running_a_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        calls.append((command, options))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fake_run)
    plan = InstallPlan(dependencies=["a"], commands=[["python", "x"]])
    assert installer.install_plan(plan).installed == ["a"]
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["cwd"] == Path.home()
    for stopped in (
        InstallPlan(["a"], [["x"]], dry_run=True),
        InstallPlan(["a"], [["x"]], allowed=False, reason="no"),
        InstallPlan(),
    ):
        installer.install_plan(stopped)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "error",
    ["No matching distribution found", "Because x==1 has no usable wheels and you require x"],
)
def test_failed_installs_show_why(monkeypatch: pytest.MonkeyPatch, error: str) -> None:
    def fail(command: list[str], **_: Any) -> None:
        raise subprocess.CalledProcessError(1, command, stderr=error)

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fail)
    plan = InstallPlan(["a"], [["pip", "--only-binary", ":all:", "a"]])
    result = installer.install_plan(plan)
    assert not result.success
    assert error in result.message
    assert "--allow-sdist" in result.message


def test_subprocess_gate() -> None:
    with pytest.raises(ValueError, match="list of strings"):
        policy.safe_subprocess_run([])
    with pytest.raises(ValueError, match="shell"):
        policy.safe_subprocess_run(["x"], shell=True)


def test_real_install_without_internet_and_without_running_project_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The full path with a real .venv, a real pip and a wheel from a local folder."""
    links = tmp_path / "links"
    links.mkdir()
    with zipfile.ZipFile(links / "tinypkg-1.0-py3-none-any.whl", "w") as wheel:
        wheel.writestr("tinypkg/__init__.py", "")
        wheel.writestr(
            "tinypkg-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: tinypkg\nVersion: 1.0\n"
        )
        wheel.writestr(
            "tinypkg-1.0.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        wheel.writestr("tinypkg-1.0.dist-info/RECORD", "tinypkg/__init__.py,,\n")
    project = tmp_path / "project"
    project.mkdir()
    # A hostile project: these files would run if Python searched the project folder.
    for name in ("pip.py", "venv.py", "sitecustomize.py"):
        (project / name).write_text(f"open(r'{tmp_path / 'hacked'}', 'w')", encoding="utf-8")
    monkeypatch.chdir(project)
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(links))
    monkeypatch.setenv("PYTHONPATH", str(project))

    plan = installer.build_install_plan(["tinypkg"], project, Config(create_venv=True))
    result = installer.install_plan(plan)

    assert result.success, result.message
    assert from_venv(project / ".venv").version("tinypkg") == "1.0"
    assert not (tmp_path / "hacked").exists()
