import subprocess

from autodep.core.config import Config
from autodep.core.models import InstallPlan
from autodep.core.policy import venv_python_path
from autodep.core.validation import split_valid_dependencies, validate_dependency_spec
from autodep.installer import build_pip_install_plan, install_plan


def test_safe_package_acceptance():
    assert validate_dependency_spec("requests") == (True, "")
    assert validate_dependency_spec("scikit-learn") == (True, "")
    assert validate_dependency_spec("zope.interface") == (True, "")


def test_unsafe_package_rejection():
    unsafe = [
        "-r",
        "-e",
        "git+https://example.com/pkg.git",
        "https://example.com/pkg.whl",
        "../localpkg",
        "pkg;echo bad",
        "pkg && echo bad",
        "requests==2.0",
        "requests[security]",
    ]

    accepted, rejected = split_valid_dependencies(unsafe)

    assert accepted == []
    assert set(rejected) == set(unsafe)


def test_venv_only_install_policy_blocks_without_project_venv(tmp_path):
    plan = build_pip_install_plan(["requests"], project_path=tmp_path, config=Config(project_root=tmp_path))

    assert plan.allowed is False
    assert "virtual environment" in plan.reason
    assert plan.commands == []


def test_venv_only_install_policy_uses_project_venv(tmp_path):
    python_path = venv_python_path(tmp_path / ".venv")
    python_path.parent.mkdir(parents=True)
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("", encoding="utf-8")
    python_path.write_text("", encoding="utf-8")

    plan = build_pip_install_plan(["requests"], project_path=tmp_path, config=Config(project_root=tmp_path))

    assert plan.allowed is True
    assert plan.commands == [
        [str(python_path), "-m", "pip", "install", "--disable-pip-version-check", "requests"]
    ]


def test_install_plan_never_uses_shell_true(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr("autodep.core.policy.subprocess.run", fake_run)
    plan = InstallPlan(
        dependencies=["requests"],
        commands=[["python", "-m", "pip", "install", "requests"]],
        allowed=True,
    )

    result = install_plan(plan)

    assert result.success is True
    assert calls
    assert calls[0][1]["shell"] is False
