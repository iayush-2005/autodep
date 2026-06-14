import json
import subprocess
import sys


def test_autodep_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "usage:" in result.stdout
    assert "Autodep: Multi-language dependency manager" in result.stdout
    assert "--dry-run" in result.stdout
    assert "--check-only" in result.stdout
    assert "--json" in result.stdout


def test_cli_dry_run_json_never_installs(tmp_path):
    (tmp_path / "main.py").write_text("import definitely_missing_autodep_pkg\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", str(tmp_path), "--dry-run", "--json"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    adapter_result = payload["adapter_results"][0]
    assert payload["dry_run"] is True
    assert adapter_result["install_result"] is None
    assert adapter_result["install_plan"]["dry_run"] is True


def test_cli_check_only_never_installs(tmp_path):
    (tmp_path / "main.py").write_text("import definitely_missing_autodep_pkg\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", str(tmp_path), "--check-only", "--json"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    adapter_result = payload["adapter_results"][0]
    assert payload["check_only"] is True
    assert adapter_result["install_result"] is None
    assert adapter_result["install_plan"]["dry_run"] is True


def test_cli_json_output_is_valid_without_yes(tmp_path):
    (tmp_path / "main.py").write_text("import definitely_missing_autodep_pkg\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "autodep.cli", str(tmp_path), "--json"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["project_root"] == str(tmp_path.resolve())
    assert payload["adapter_results"][0]["install_result"] is None
