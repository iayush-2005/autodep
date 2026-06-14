# Security Policy

## Supported Versions

`autodep` is pre-1.0. Security fixes are applied to the current mainline
development version.

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories if
available, or by contacting the maintainer directly through the repository
profile.

Please include:

- affected version or commit
- operating system and Python version
- reproduction steps
- expected vs actual behavior
- any relevant logs or sample project structure

## Security Scope

Security-sensitive areas include:

- dependency spec validation
- subprocess execution
- virtual environment policy
- path traversal and symlink handling
- scanning behavior for untrusted projects
- JSON output intended for automation

## Current Safety Guarantees

- Project source is parsed with `ast`; it is not imported or executed during
  scanning.
- Install specs are validated before pip is invoked.
- Pip commands use argument lists only.
- `shell=True` is not used.
- Installs require a project-local `.venv` unless `--force` is supplied.
- `--dry-run` and `--check-only` do not install dependencies.
