# Changelog

All notable changes to this project will be documented in this file.

This project follows a practical pre-1.0 changelog style. Breaking changes may
occur before a stable release.

## 0.1.0 - Unreleased

### Added

- Safety-first Python dependency scanner and installer planning flow.
- Layered architecture with CLI, core orchestration, adapter, policy, config,
  and UI modules.
- Python adapter for project detection, scanning, dependency checking, install
  planning, and install execution.
- Structured result models for scans, checks, install plans, and project
  analysis.
- CLI flags for `--dry-run`, `--check-only`, `--yes`, `--json`, `--no-color`,
  and `--force`.
- Central ignore rules, symlink escape prevention, large-file skipping, and
  parse error reporting.
- Dependency spec validation before pip install.
- Venv-only install policy requiring a project-local `.venv` by default.
- Tests for scanner hardening, dependency validation, CLI behavior, adapter
  detection, stdlib filtering, local module filtering, and import mapping.
- GitHub CI workflow, security policy, contributing guide, demo docs, and MIT
  license.

### Changed

- Refactored from a Python-only CLI flow into a structured adapter-oriented
  architecture.
- README rewritten for GitHub portfolio and recruiter review.

### Security

- Rejected unsafe dependency specs including pip flags, editable installs,
  URLs, VCS specs, local paths, shell metacharacters, version specifiers, and
  extras by default.
- Ensured install subprocesses use argument lists and never `shell=True`.
