# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com), and versions follow
[Semantic Versioning](https://semver.org). Before 1.0, a minor version may contain breaking changes.

## 0.2.0 - 2026-12-23

### Security

- **A `pip.py` file in the scanned project was executed during installs.** Programs now start in an
  isolated mode, outside the project folder.
- Unknown imports are no longer installed under a guessed name. Every package is checked first.
- Project files can no longer switch off the `.venv` rule.
- File names can no longer send control codes to the terminal.
- A Python program stored inside the project is never started.

### Added

- Interactive session: run `autodep` without arguments.
- Comparison with declared dependencies: undeclared, unused and misplaced (AD001 to AD003).
- Safety guard for suspicious and vulnerable packages (AD004, AD005), with `--allow`.
- `--check` for CI, `--strict`, `--format github` and `--format sarif`, and a pre-commit hook.
- `--write` for `pyproject.toml`, requirements files and script headers (PEP 723).
- uv support, `--create-venv`, `--installer`, `--allow-sdist`, `--offline` and `cooldown_days`.
- Jupyter notebooks, single scripts, and imports in files that use newer Python syntax.
- Settings in `[tool.autodep]`, with `mapping`, `ignore`, `private` and `accepted_risks`.
- Optional AI helper that suggests and explains, off by default.
  `/ai local` lists the models Ollama has, and cloud models are not mistaken for local ones.

### Changed

- **Needs Python 3.11 or newer.** Python 3.10 is no longer supported by its authors.
- **`autodep` without arguments opens the session** in a terminal. Use `autodep .` for one run.
- **`requirements.txt` is no longer replaced by `pip freeze`** after an install. Use `--write`.
- Only wheels are installed, and all packages are installed in one step.
- Declared versions are respected when installing.
- Exit code 2 now means wrong usage or settings. With `--yes`, a stopped or impossible install
  gives 1.
- The JSON output has new fields. Existing names are unchanged, but `confidence` and `reason` have
  new values, `optional` packages are listed separately, and `adapters` results include `findings`.

### Fixed

- Installed packages were looked up in autodep's own environment instead of the project's.
- Folders such as `scripts/` were taken for PyPI packages, and `google.cloud` for `google`.
- Packages with a folder called `env`, `build` or `dist` were only partly scanned.
- `--json --yes` mixed log lines into the JSON.
- `--force` could install into the system Python instead of the active environment.
- Notebooks that import each other are recognised, and indented cells are read completely.
- A half-finished install inside `.venv` no longer causes a crash.
- `scripts/venv_setup.py` and the start scripts did not work without a prepared environment.

### Removed

- The `autodep-gui` command and `launch.py`. Use `autodep`, `./start.sh` or `start.bat`.
- `requirements.txt`, `requirements-dev.txt` and the `dev` extra. Use `make install`.
- `project_structure`, replaced by `docs/DESIGN.md`.
- The `export_requirements` setting, and unused functions kept for older callers.

## 0.1.0 - never released

- First version: import scanner, `.venv` rule, dry run and JSON output.
