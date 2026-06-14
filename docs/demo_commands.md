# Demo Commands

These commands are safe demo flows. They do not install packages.

```bash
autodep examples/sample_python_project --dry-run
```

Shows the detected adapter, scan summary, dependency status, and install plan
if missing dependencies are found. No install is performed.

```bash
autodep examples/sample_python_project --check-only --json
```

Emits machine-readable JSON for automation or review. No install is performed.

For module execution during local development:

```bash
python -m autodep.cli examples/sample_python_project --dry-run
python -m autodep.cli examples/sample_python_project --check-only --json
```
