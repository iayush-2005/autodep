# autodep

[![CI](https://github.com/iayush-2005/autodep/actions/workflows/ci.yml/badge.svg)](https://github.com/iayush-2005/autodep/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Safety-first dependency discovery and install planning for Python projects.

`autodep` scans a project, identifies likely third-party dependencies, filters
standard-library and local modules, and builds an explicit install plan before
making changes. It is designed as a clean portfolio-grade CLI project with a
layered adapter architecture that can grow beyond Python.

The project name is currently `autodep`. `DepPilot` is only a possible future
rename and is not used by the package or CLI.

## Problem

Small Python projects often accumulate missing dependencies that are discovered
only when code fails at runtime. A naive auto-installer can make that worse by
installing unsafe specs, following unexpected paths, or mutating the wrong
environment.

`autodep` approaches the problem conservatively: scan without executing project
code, report what was found, reject unsafe package specs, and require a
project-local virtual environment before installing by default.

## Key Features

- Python project detection using `.py` files, `pyproject.toml`, or
  `requirements.txt`.
- AST-based import scanning without importing or executing project modules.
- Central ignore rules for VCS folders, caches, virtual environments, build
  output, `site-packages`, and dependency directories.
- Symlink escape prevention and oversized-file skipping.
- Structured scan diagnostics for skipped files and parse errors.
- Import-to-distribution mapping for common packages:
  `PIL -> Pillow`, `sklearn -> scikit-learn`, `cv2 -> opencv-python`,
  `yaml -> PyYAML`, and `bs4 -> beautifulsoup4`.
- Standard-library and local project module filtering.
- Safety-first pip install planning with rejected unsafe dependency specs.
- CLI modes for `--dry-run`, `--check-only`, `--yes`, `--json`, and
  `--no-color`.

## Why It Matters

This project demonstrates practical backend engineering concerns in a compact
CLI codebase:

- secure defaults over convenience-first mutation
- explicit boundaries between CLI, orchestration, adapters, policy, and UI
- test coverage for path traversal, symlink handling, dependency validation,
  virtual environment policy, JSON output, and non-mutating modes
- release hygiene with package metadata, CI, changelog, security policy, and
  contribution docs

## Architecture

```text
autodep/
  cli.py                    # argument parsing, confirmation, output selection
  core/
    base_adapter.py         # adapter contract
    config.py               # defaults and .autodeprc loading
    discovery.py            # built-in adapter discovery
    ignore.py               # central ignore rules
    models.py               # structured results and install plans
    orchestrator.py         # detection, scan, check, plan orchestration
    policy.py               # root/venv/subprocess safety policy
    validation.py           # dependency spec validation
  adapters/
    python_adapter.py       # Python detection, scan, check, install planning
  ui/
    console.py              # Rich/plain console rendering
    json.py                 # JSON serialization
  scanner.py                # secure Python scanner plus compatibility API
  checker.py                # environment checks plus compatibility API
  installer.py              # safe pip plans/execution plus compatibility API
  import_utils.py           # Python import normalization
```

The CLI does not contain dependency scanning or install logic. The core
orchestrator selects adapters, returns structured results, and applies safety
policy. Only the Python adapter is implemented today, but the design supports
multi-adapter projects.

## Security-First Design

`autodep` is intentionally conservative:

- It parses source files with `ast` and never imports project modules while
  scanning.
- It resolves project roots and rejects symlink escapes outside the scan root.
- It skips oversized files using a configurable max file size.
- It reports parse errors and skipped files instead of silently hiding them.
- It validates install specs before `pip` is invoked.
- It rejects pip flags, editable installs, URLs, VCS specs, local paths,
  version specifiers, extras, environment markers, and shell metacharacters by
  default.
- It runs subprocesses with argument lists only; `shell=True` is not used.
- It requires a real project-local `.venv` containing `pyvenv.cfg` before
  mutating installs unless `--force` is supplied.
- `--dry-run` and `--check-only` never install packages.
- Requirements export uses an atomic replace and keeps a backup when replacing
  an existing `requirements.txt`.

## CLI Usage

```bash
autodep
autodep /path/to/project
autodep /path/to/project --dry-run
autodep /path/to/project --check-only
autodep /path/to/project --check-only --json
autodep /path/to/project --yes
autodep /path/to/project --no-color
autodep /path/to/project --force --yes
```

Default mode scans and checks the project, shows the exact install plan when
missing dependencies exist, then asks for confirmation before installing.
`--yes` skips confirmation. In `--json` mode, output is machine-readable and
does not prompt; use `--json --yes` for non-interactive installation.

## Demo Output

Command:

```bash
autodep examples/sample_python_project --dry-run
```

Representative output:

```text
Project root: examples/sample_python_project
Detected adapters: python
Scanned files: 2
Skipped files: 0
Parse errors: 0
Missing dependencies: requests, Pillow
Install allowed: no
install requires approved project virtual environment: examples/sample_python_project/.venv
```

The exact dependency status depends on the active environment and whether the
sample project has its own `.venv`.

## Installation

This repository is intended for local development and portfolio review. It has
not been published to PyPI.

```bash
git clone https://github.com/iayush-2005/autodep.git
cd autodep
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

After installation:

```bash
autodep --help
```

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m py_compile autodep/*.py autodep/core/*.py autodep/adapters/*.py autodep/ui/*.py scripts/venv_setup.py tests/*.py
```

The CI workflow runs the editable install, tests, and compile sanity check on
Python 3.10, 3.11, and 3.12.

## Configuration

If present, `.autodeprc` is loaded as a JSON object:

```json
{
  "ignore_patterns": [".custom_cache"],
  "max_file_size": 1048576,
  "symlink_policy": "allow-in-root",
  "require_venv": true,
  "enabled_adapters": ["python"],
  "export_requirements": true
}
```

Configured `ignore_patterns` extend the built-in safety ignores instead of
replacing them.

## Limitations

- Only the Python adapter is implemented.
- Dependency inference is based on static imports, so dynamic imports are not
  detected.
- Default install validation accepts only plain distribution names.
- `--force` is available for manual override, but normal use should prefer a
  project-local `.venv`.

## Roadmap

- Adapter plugin discovery through Python entry points.
- Node.js adapter for `package.json` and JavaScript/TypeScript imports.
- Go adapter for `go.mod` and package usage.
- Rust adapter for `Cargo.toml`.
- Better reporting formats for CI systems.
- Optional dependency policy profiles for teams.

## Recruiter-Focused Technical Highlights

- Layered CLI architecture with explicit core/adapters/UI/security boundaries.
- Dataclass-based structured results for scan, check, install plan, and install
  execution.
- Security-critical tests for symlink escape prevention, oversized-file
  skipping, dependency validation, venv-only policy, dry-run/check-only modes,
  JSON output, stdlib filtering, and local module detection.
- Release-ready repository hygiene: MIT license, changelog, CI workflow,
  security policy, contribution guide, demo project, and project description
  materials.

## License

MIT. See [LICENSE](LICENSE).
