<p align="center">
  <img src="https://raw.githubusercontent.com/iayush-2005/autodep/main/docs/assets/hero.svg" alt="autodep matches import yaml to PyYAML, google.adk to google-adk, and stops the misspelled reqeusts" width="860">
</p>

<p align="center">
  <a href="https://github.com/iayush-2005/autodep/actions/workflows/ci.yml"><img src="https://github.com/iayush-2005/autodep/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/python-3.11%20to%203.15-3776ab" alt="Python 3.11 to 3.15">
  <a href="https://github.com/iayush-2005/autodep/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f" alt="MIT licence"></a>
</p>

**autodep reads your Python code, works out which packages it really needs, and compares that
with what you have declared and installed.** It then offers to fix the difference, after showing
you the exact change.

It never runs the code it looks at, and it does not trust a package just because the name exists.
AI tools sometimes invent package names, and attackers register them. autodep checks each
unfamiliar name before it gets near your computer.

## Quick start

You need Python 3.11 or newer. Install autodep from GitHub:

```bash
uv tool install git+https://github.com/iayush-2005/autodep
# or: pipx install git+https://github.com/iayush-2005/autodep
```

Then go to a project and start it:

```bash
cd ~/code/my-project
autodep
```

<p align="center">
  <img src="https://raw.githubusercontent.com/iayush-2005/autodep/main/docs/assets/session.svg" alt="A session that lists six problems in a project, explains one of them and shows a file change before asking" width="860">
</p>

## What it does

- **Finds what you use.** Imports in `.py` files and Jupyter notebooks, including optional
  imports, type-checking imports and code written for a newer Python.
- **Compares it with what you declared** in `pyproject.toml`, `requirements*.txt`, `setup.cfg`,
  `setup.py`, `Pipfile`, Poetry tables or a script's own header
  ([PEP 723](https://peps.python.org/pep-0723/)).
- **Stops dangerous packages:** names that do not exist, are misspelled, are only days old, are
  quarantined by PyPI, or contain something other than what you import.
- **Fixes it when you say yes.** Installs with uv or pip into the project's `.venv`, and adds
  packages to your dependency file without disturbing comments or layout.
- **Works in CI**, with clear exit codes, GitHub annotations and SARIF.

## Using it

### The interactive session

Plain `autodep` opens a session. Type `/` to see the commands.

| Command | What it does |
|---|---|
| `/scan` | Look at the project again |
| `/install` | Install missing packages, creating `.venv` if needed |
| `/write` | Add missing packages to your dependency file |
| `/why NAME` | Show where a package is used and declared |
| `/allow NAME` | Trust a package that was stopped, for this session |
| `/suggest` | Ask the [AI helper](#ai-helper-optional) about unknown imports |
| `/ai`, `/offline`, `/help`, `/quit` | Settings, help and leaving |

### One command at a time

| Command | What it does |
|---|---|
| `autodep .` | Show the report and the plan, then ask |
| `autodep . --dry-run` | Show the plan and stop |
| `autodep . --write` | Also add missing packages to your files |
| `autodep . --write --no-install` | Only edit the files |
| `autodep . --create-venv` | Create `.venv` first if there is none |
| `autodep script.py --write` | Put a script's packages in its header, ready for `uv run script.py` |
| `autodep . --check` | For CI: change nothing, exit with 1 on errors |
| `autodep . --json` | The full result for other programs |

`autodep --help` lists every option. Exit codes: **0** fine, **1** problems found or an install
failed, **2** wrong usage or settings.

### In GitHub Actions

```yaml
- uses: actions/checkout@v7
- run: pipx run --spec git+https://github.com/iayush-2005/autodep autodep . --format github
```

Errors appear next to the line that caused them. For the Security tab, use `--format sarif`.

### With pre-commit

```yaml
repos:
  - repo: https://github.com/iayush-2005/autodep
    rev: main # better: a full commit hash
    hooks:
      - id: autodep
```

## Rules

| Code | Meaning | Level |
|---|---|---|
| AD001 | The code imports a package that is not declared | error, or warning in tests |
| AD002 | A package is declared but never imported | warning |
| AD003 | The program needs a package that is only listed for development | error |
| AD004 | A package name looks made up, misspelled or too new | error |
| AD005 | This version has a known security problem | error if a fixed version exists |
| AD006 | autodep cannot tell which package provides an import | warning |

`--check` fails on errors. Add `--strict` to fail on warnings too.

## How it decides

<p align="center">
  <img src="https://raw.githubusercontent.com/iayush-2005/autodep/main/docs/assets/decision.svg" alt="Seven steps of evidence that turn an import into a package, followed by the safety guard" width="860">
</p>

The built-in list was made by reading the file list inside the newest wheel of the 5,000 most
downloaded packages, with the ranking from
[top-pypi-packages](https://hugovk.dev/top-pypi-packages/). For anything else, autodep reads the
same list from PyPI by downloading only the end of the wheel. Nothing is unpacked.

## Safety and privacy

- Your code is parsed as text. It is never imported or run, and neither is `setup.py`.
- Nothing is installed or written without a plan and your yes. `--yes` is the only exception.
- Only ready-made wheels are installed, because building a package runs its code.
  `--allow-sdist` changes that.
- A project's own settings can make autodep stricter, never less safe.
- Only package names go to PyPI. Code, paths and file names stay on your computer. Names that
  match your `private` setting are not sent either.
- There is no telemetry.

The full list, with its limits, is in [SECURITY.md](https://github.com/iayush-2005/autodep/blob/main/SECURITY.md).

## AI helper (optional)

It is off by default. When it is on, you can ask questions in the session, and `/suggest` can
propose packages for unknown imports. It cannot install or write anything, and every name it
proposes has to pass the same safety guard.

With [Ollama](https://ollama.com) running, nothing leaves your computer. This lists the models you
have, or starts the only one:

```text
/ai local
```

Models that Ollama marks as `cloud` run on its servers, so autodep treats them like any other
service.

For any other service that offers an OpenAI-compatible API, set these before you start autodep:

```bash
export AUTODEP_AI_URL=https://example.com/v1
export AUTODEP_AI_MODEL=model-name
export AUTODEP_AI_KEY=...   # never put this in a file you commit
```

autodep then shows you what it is about to send, and asks first.

## Settings

Put them in `pyproject.toml`. All of them are optional.

```toml
[tool.autodep]
ignore = ["gunicorn"]            # packages to leave out of the report
private = ["mycompany-*"]        # never look these up on PyPI
accepted_risks = ["CVE-2025-1"]  # known problems that cannot affect you; only changes the report
ignore_patterns = ["generated"]  # files and folders to skip
min_package_age_days = 60        # default 30, can only be raised
cooldown_days = 7                # only install versions at least this old, default 0
max_file_size = 1048576          # bytes; notebooks may be 20 times larger
symlink_policy = "skip"          # default: follow file links inside the project

[tool.autodep.mapping]
"company.tools" = "mycompany-tools"   # import name = package name
```

A JSON file called `.autodeprc` with the same names works too.

## Limits

- Imports built from text while a program runs cannot be seen, because nothing is run.
- Security problems are checked for exact pins and for packages about to be installed. For
  everything in your environment, use [pip-audit](https://pypi.org/project/pip-audit/) or `uv audit`.
- autodep is tested on Linux. The Windows and macOS tests run on GitHub but are not required yet.
- Python is the only language so far.

[deptry](https://github.com/fpgmaas/deptry) is an excellent, faster choice if you only need the
comparison in CI.

## Contributing

`make install`, `make check`, `make pr`. The details are in [CONTRIBUTING.md](https://github.com/iayush-2005/autodep/blob/main/CONTRIBUTING.md),
and the design is explained in [docs/DESIGN.md](https://github.com/iayush-2005/autodep/blob/main/docs/DESIGN.md).

## Licence

[MIT](https://github.com/iayush-2005/autodep/blob/main/LICENSE) © Ayush Thakur
