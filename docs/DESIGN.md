# Design

This document explains how autodep is built and why. Part 1 is the overview (high-level design).
Part 2 covers each module (low-level design). Part 3 records the decisions.

## 1. High-level design

### Purpose

Answer three questions about a Python project, without running it:

1. Which packages does the code use?
2. Does that match what is declared and what is installed?
3. Is it safe to fix the difference?

### Principles

| Principle | What it means in the code |
|---|---|
| Never run the project | Files are parsed as text. The environment is read from its files. |
| Evidence before guessing | A guessed package must be shown to contain the import. |
| Plan, ask, change | Planning cannot change anything. Changes need a yes, or `--yes`. |
| The project is not trusted | Its settings may add safety, not remove it. Its text is cleaned before printing. |
| Little to install | Three dependencies: rich, tomlkit and prompt-toolkit. |

### Overview

![Architecture](assets/architecture.svg)

### One run, step by step

```mermaid
sequenceDiagram
    actor User
    participant UI as cli.py or session.py
    participant A as python_adapter.py
    participant P as PyPI
    participant C as Your computer
    User->>UI: autodep . --write
    UI->>A: analyze
    A->>C: read code, dependency files and .venv
    A->>A: match imports to packages
    A->>P: ask about unfamiliar and exactly pinned names
    P-->>A: age, status, contents, known problems
    A-->>UI: findings, install plan, file changes
    UI->>User: show everything and ask
    User-->>UI: yes
    UI->>A: apply
    A->>C: run uv or pip, then save the files
```

If the install fails, no dependency file is changed.

### Trust boundaries

| Source | Trusted? | Protection |
|---|---|---|
| Command line, environment variables | Yes | It is the user |
| The scanned project | No | Parsed only; links out of the project refused; size limits; text cleaned |
| The project's `.venv` | Partly | Read as files. Its Python starts only for a confirmed install, and only if the program lies outside the project |
| PyPI answers | Partly | HTTPS, no redirects, two fixed hosts, size limit, checked shapes |
| AI answers | No | Names must pass the guard; text is only shown |

### What leaves the computer

| To | What | When |
|---|---|---|
| `pypi.org` | Package names, exact versions | Packages that are undeclared, missing, unfamiliar or pinned, unless `--offline` or `private` |
| `files.pythonhosted.org` | A request for the end of one wheel | Guessed packages |
| Your AI server | Import names, package names, finding texts, your question | Only when switched on, and after a yes for servers elsewhere |
| Package indexes | Whatever uv or pip send | Only during a confirmed install |

## 2. Low-level design

### Modules

| Module | Job | Must not |
|---|---|---|
| `cli.py` | Flags, confirmation, exit codes | Contain dependency logic |
| `ui/session.py` | Commands of the interactive session | Change anything without asking |
| `ui/console.py`, `ui/ci.py`, `ui/json.py` | Turn results into text | Decide anything |
| `core/orchestrator.py` | Run adapters, apply confirmed plans | Know about Python packaging |
| `core/base_adapter.py` | What a language must provide | |
| `adapters/python_adapter.py` | Connect the parts below | |
| `scanner.py` | Imports with place and scope | Execute anything |
| `declared.py` | Dependency files | Execute `setup.py` |
| `environment.py` | Installed packages, from files | Start an interpreter |
| `import_utils.py` | Import to package | Use the network |
| `packages.py`, `data/packages.txt` | Knowledge about popular packages | Use the network |
| `pypi.py`, `wheel.py` | Public facts and wheel contents | Contact other hosts |
| `guard.py` | May this package be used? | |
| `findings.py` | The AD rules | |
| `installer.py`, `writer.py` | Plan and make changes | Skip the plan |
| `core/policy.py` | `.venv` rules, the only `subprocess.run` | Use a shell |
| `ai.py` | Optional questions and suggestions | Install, write, or read project settings |

### Main data types (`core/models.py`)

| Type | Meaning |
|---|---|
| `ImportUse` | One import: module, file, line, scope |
| `DependencyCandidate` | One package that the code uses, with all its uses |
| `DeclaredDependency` | One entry in a dependency file |
| `Finding` | One AD result, with place and tip |
| `InstallPlan`, `WritePlan` | Exact commands or new file text, before anything happens |
| `ProjectAnalysisResult` | Everything together; `to_dict()` is the JSON output |

### Scopes

| Scope | When | Effect |
|---|---|---|
| `runtime` | Normal code | Missing is an error |
| `dev` | `tests/`, `docs/`, `examples/`, `conftest.py`, … | Missing is a warning; written to the dev group |
| `typing` | Under `if TYPE_CHECKING` | Like `dev` |
| `optional` | `try/except ImportError`, version or platform checks | Never reported or installed |

When a package is used in several scopes, the first in this list wins.

### From import to package

![How it decides](assets/decision.svg)

- **Local code follows Python's rules.** A folder without `__init__.py` loses against an installed
  package of the same name, so `docker/build.py` does not hide the package `docker`. A file in
  `tests/` does not hide a package that the program uses.
- **Shared names are not guessed.** `google` belongs to many packages. If `google.x` is unknown,
  autodep reports AD006 instead of choosing one.

### The guard

The checks run in this order, and the first one that fails gives the reason: exists, not
quarantined, has files, old enough, not a lookalike, contains the import, no avoidable security
problem. Two are relaxed on purpose:

- A lookalike the user declared passes once it is a year old, because fakes are usually removed
  long before that, and many honest names are close to each other.
- A known problem in the newest version only warns, because there is nothing better to choose.

### Editing files

The new text is planned in memory and shown as a diff. TOML edits are parsed again and compared
with the expected data, so an edit that loses anything is refused. Saving goes through a temporary
file, and only if the original has not changed since it was read.

### Cache

Answers live in the user's cache folder (`AUTODEP_CACHE_DIR` overrides it) for one day. Wheel
contents never expire, because a published file cannot change. A damaged entry is loaded again.

### Adding a language

Implement `BaseAdapter` and add it to `core/discovery.py`. The orchestrator, session, JSON, GitHub
and SARIF output work with any adapter.

## 3. Decisions

### Rust: not now

The question was measured on Django (2,912 files, 19 MB of code, two CPU cores):

| Step | Time |
|---|---|
| Whole scan, before tuning | 7.3 s |
| Whole scan, after tuning the Python code | 4.1 s |
| Python's own parser, which is already written in C | 2.5 s |
| Prototype that reads and parses with the Rust crate `rustpython-parser` | 1.5 s |

ruff's Rust parser is faster than that crate, so a native part could save a few seconds here. It
would also need a compiled build for every system and Python version, and installing from GitHub
would need a Rust compiler. Projects with a few hundred files take about a second or less, so that
cost is not worth it. **Look again if** scanning real projects regularly takes more than ten
seconds. `scanner.scan_file` is the only function that would be replaced.

### AI: a helper, not a decision maker

A model is good at explaining and at guessing which package belongs to an odd import. It is also
the source of invented package names. So it may suggest, and the guard decides. One small client
for the OpenAI-compatible format covers local and hosted models without another dependency.

### Interface: a prompt in the normal terminal

Terminal agents such as Claude Code and Codex share a pattern: a prompt at the bottom, `/commands`,
approval before changes, and output that stays in the scrollback. autodep follows that pattern with
prompt-toolkit. A full-screen interface would lose the scrollback and need a bigger library.

### Lock files: left to uv and pip

Both write good lock files already. autodep edits the declared dependencies, then reminds you to
run `uv lock`.

### Python 3.10: dropped

It reached its end of life in October 2026, and 3.11 brought `tomllib`.
