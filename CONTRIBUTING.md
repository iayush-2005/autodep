# Contributing

Thanks for your interest in improving `autodep`.

## Development Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Local Checks

```bash
python -m pytest
python -m py_compile autodep/*.py autodep/core/*.py autodep/adapters/*.py autodep/ui/*.py scripts/venv_setup.py tests/*.py
```

## Contribution Guidelines

- Keep safety-first behavior intact.
- Do not add install behavior that bypasses dependency validation.
- Do not use `shell=True` for subprocess calls.
- Keep adapter-specific logic inside adapters.
- Keep CLI code focused on arguments, confirmation, and presentation.
- Add focused tests for security-sensitive behavior.
- Update README or docs when behavior changes.

## Pull Request Checklist

- Tests pass locally.
- New behavior is covered by tests.
- CLI output remains usable in both Rich and JSON modes.
- `--dry-run` and `--check-only` remain non-mutating.
- Documentation is updated when user-facing behavior changes.
