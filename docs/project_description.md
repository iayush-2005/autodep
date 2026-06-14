# Project Description

## Short GitHub Description

Safety-first Python dependency scanner and install planner with a layered
adapter architecture, secure CLI modes, JSON output, and tests for
security-critical behavior.

## Resume Bullet

- Built `autodep`, a safety-first Python CLI that statically scans imports,
  filters stdlib/local modules, maps imports to package distributions, validates
  install specs, and enforces project-local virtual environments with tests for
  symlink escape prevention, dry-run/check-only behavior, and JSON output.

## LinkedIn Project Description

`autodep` is a Python CLI project focused on secure dependency discovery and
install planning. It uses a layered architecture with CLI, orchestration,
adapter, policy, config, and UI modules. The current Python adapter scans source
files without executing project code, filters standard-library and local
modules, maps common import names to distributions, and builds an explicit pip
install plan before any mutation. The project includes tests, CI, security
documentation, and a demo project for review.

## Technical Deep Dive

The project separates user interaction from dependency logic. The CLI handles
arguments, output format, and confirmation. The core orchestrator discovers
adapters, runs scan/check/plan stages, and returns structured dataclass results.
The Python adapter owns Python-specific scanning, import normalization,
dependency checks, and pip planning. Security policy is centralized around root
containment, symlink handling, dependency spec validation, virtual environment
selection, and subprocess execution. This keeps safety-sensitive logic testable
and reusable.

## Interview Explanation

I built `autodep` to solve a common developer workflow problem without taking
unsafe shortcuts. Instead of importing code or installing whatever string appears
in a file, the tool performs static AST scanning, reports diagnostics, filters
local and standard-library modules, validates dependency specs, and requires a
project-local virtual environment before installing. The codebase is structured
so future languages can be added as adapters without rewriting the CLI.

## Architecture Explanation

```text
CLI/UI -> Core Orchestrator -> Adapter -> Security/Policy Helpers
                 |
                 +-> Structured Models
                 +-> Config and Ignore Rules
```

- CLI/UI: argument parsing, Rich/plain output, JSON output, confirmation.
- Core: adapter discovery, scan/check/install-plan orchestration.
- Adapter: language-specific detection, scanning, dependency checking, and
  install execution.
- Security/policy: root containment, symlink rules, dependency validation,
  venv-only installs, and safe subprocess execution.

## Security Highlights

- No project code execution during scanning.
- Symlink escape prevention.
- Oversized-file skipping.
- Parse errors and skipped files are reported.
- Unsafe dependency specs are rejected before pip.
- Subprocesses use argument lists only.
- Installs require a real project-local `.venv` unless explicitly forced.
- `--dry-run` and `--check-only` are non-mutating.

## Future Improvements

- Entry-point based plugin discovery.
- Node.js adapter for JavaScript/TypeScript projects.
- Go adapter for `go.mod` workflows.
- Rust adapter for `Cargo.toml` workflows.
- CI-friendly report formats.
- Optional organization-level dependency policy profiles.
