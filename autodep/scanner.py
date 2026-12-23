"""Find imports in Python files and notebooks by reading them. Nothing is ever executed."""

from __future__ import annotations

import ast
import io
import json
import os
import re
import tokenize
import warnings
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

from autodep.core.config import NOTEBOOK_SIZE_FACTOR, Config
from autodep.core.ignore import is_generated_folder, matches_ignore
from autodep.core.models import (
    DEV,
    OPTIONAL,
    RUNTIME,
    TYPING,
    DependencyCandidate,
    ImportUse,
    ScanIssue,
    ScanResult,
)
from autodep.core.policy import is_relative_to, resolve_root

_DEV_FOLDERS = frozenset({"test", "tests", "testing", "docs", "doc", "benchmarks", "examples"})
_DEV_FILES = frozenset({"conftest.py", "noxfile.py", "setup.py", "tasks.py", "fabfile.py"})
_IMPORT_ERRORS = frozenset({"ImportError", "ModuleNotFoundError", "Exception", "BaseException"})

# Used only when a file does not parse, for example because it is newer than our Python.
_IMPORT_LINE = re.compile(
    r"^[ \t]*(?:lazy[ \t]+)?(?:from[ \t]+(?P<source>[A-Za-z_][\w.]*)[ \t]+(?:lazy[ \t]+)?import\b"
    r"|import[ \t]+(?P<names>[A-Za-z_][\w. \t,]*))"
)


# -- one file ---------------------------------------------------------------------------


class _ImportCollector:
    """Walks statements only. Imports cannot hide inside expressions, and skipping those
    makes a large project several times faster than visiting every node."""

    def __init__(self, file: str) -> None:
        self.file = file
        self.found: list[ImportUse] = []

    def _add(self, module: str, full_name: str, line: int, scope: str) -> None:
        self.found.append(ImportUse(module, full_name, self.file, line, scope))

    def walk(self, body: list[ast.stmt], scope: str) -> None:
        for node in body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self._add(alias.name, alias.name, node.lineno, scope)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    for alias in node.names:
                        full = node.module if alias.name == "*" else f"{node.module}.{alias.name}"
                        self._add(node.module, full, node.lineno, scope)
            elif isinstance(node, ast.If):
                inner, other = _scopes_of_condition(node.test, scope)
                self.walk(node.body, inner)
                self.walk(node.orelse, other)
            elif isinstance(node, (ast.Try, ast.TryStar)):
                guarded = any(_catches_import_error(handler) for handler in node.handlers)
                inner = _narrow(scope, OPTIONAL) if guarded else scope
                self.walk(node.body, inner)
                for handler in node.handlers:
                    self.walk(handler.body, inner)
                self.walk(node.orelse, scope)
                self.walk(node.finalbody, scope)
            elif isinstance(node, ast.Match):
                for case in node.cases:
                    self.walk(case.body, scope)
            else:  # functions, classes, loops and with blocks
                for name in ("body", "orelse"):
                    nested = getattr(node, name, None)
                    if nested:
                        self.walk(nested, scope)

    def dynamic_imports(self, tree: ast.AST, scope: str) -> None:
        """importlib.import_module("name") and __import__("name")."""
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else None
            called = node.func.id if isinstance(node.func, ast.Name) else called
            first = node.args[0]
            if (
                called in {"__import__", "import_module"}
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and _is_module_name(first.value)
            ):
                # Often used for plugins that may be absent, so never treat it as required.
                self._add(first.value, first.value, node.lineno, _narrow(scope, OPTIONAL))


def _is_module_name(text: str) -> bool:
    return bool(text) and all(part.isidentifier() for part in text.split("."))


def _narrow(outer: str, inner: str) -> str:
    """Code in tests stays "dev" whatever is wrapped around the import."""
    return outer if outer == DEV else inner


def _scopes_of_condition(test: ast.expr, scope: str) -> tuple[str, str]:
    names = {getattr(node, "attr", getattr(node, "id", "")) for node in ast.walk(test)}
    if "TYPE_CHECKING" in names and not isinstance(test, ast.UnaryOp):
        return _narrow(scope, TYPING), scope
    if names & {"version_info", "platform", "PY2", "PY3"} or {"os", "name"} <= names:
        return _narrow(scope, OPTIONAL), _narrow(scope, OPTIONAL)
    return scope, scope


def _catches_import_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    caught = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(ast.unparse(item).rsplit(".", 1)[-1] in _IMPORT_ERRORS for item in caught)


def imports_in_source(source: str, file: str, scope: str = RUNTIME) -> list[ImportUse]:
    """Raise SyntaxError when the source cannot be parsed."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # '\d' in a scanned file is not our business
            tree = ast.parse(source, filename=file)
        collector = _ImportCollector(file)
        collector.walk(tree.body, scope)
        if "import_module" in source or "__import__" in source:
            collector.dynamic_imports(tree, scope)
    except (RecursionError, MemoryError, ValueError) as exc:
        raise SyntaxError(f"too complex or not text: {exc}") from exc
    return collector.found


def imports_by_line(source: str, file: str, scope: str = RUNTIME) -> list[ImportUse]:
    """Fallback for files that do not parse: read lines that look like imports.

    Text inside quotes and comments is removed first where possible.
    """
    found: list[ImportUse] = []
    for number, line in enumerate(_without_strings(source).splitlines(), start=1):
        match = _IMPORT_LINE.match(line)
        if match is None:
            continue
        if match["source"]:
            found.append(ImportUse(match["source"], match["source"], file, number, scope))
            continue
        for item in match["names"].split(","):
            module = item.strip().split(" ")[0]
            if _is_module_name(module):
                found.append(ImportUse(module, module, file, number, scope))
    return found


def _without_strings(source: str) -> str:
    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match[0])

    return re.sub(r'"""(?:[^\\]|\\.)*?"""|\'\'\'(?:[^\\]|\\.)*?\'\'\'', blank, source, flags=re.S)


HEADER = re.compile(r"(?m)^# /// script\s*$\n(?P<body>(?:^#(?:| .*)$\n)+?)^# ///\s*$")


def script_header(source: str) -> str | None:
    """Return the TOML inside a PEP 723 `# /// script` block, or None."""
    if "# /// script" not in source:
        return None
    match = HEADER.search(source.replace("\r\n", "\n") + "\n")
    if match is None:
        return None
    return "".join(
        line[2:] if line.startswith("# ") else line[1:] for line in match["body"].splitlines(True)
    )


def notebook_cells(text: str) -> Iterator[tuple[int, str]]:
    """Yield (cell number, Python source) with IPython-only lines blanked out."""
    document = json.loads(text)
    if not isinstance(document, dict):
        raise ValueError("not a notebook")
    cells = document.get("cells")
    if cells is None:  # notebook format 3
        cells = [cell for sheet in document.get("worksheets", []) for cell in sheet["cells"]]
    for number, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        raw = cell.get("source", cell.get("input", ""))
        source = raw if isinstance(raw, str) else "".join(raw or [])
        lines = source.splitlines()
        first = next((line for line in lines if line.strip()), "")
        # Jupyter removes the indentation of the first line from the whole cell.
        indent = first[: len(first) - len(first.lstrip())]
        lines = [line.removeprefix(indent) for line in lines]
        first = first.strip()
        if first.startswith("%%") and first.split()[0] not in {"%%time", "%%timeit", "%%capture"}:
            continue  # %%bash, %%html, ... are other languages
        yield number, "\n".join(_blank_magic(line) for line in lines)


def _blank_magic(line: str) -> str:
    stripped = line.lstrip()
    indent = line[: len(line) - len(stripped)]
    is_magic = stripped.startswith(("%", "!", "?")) or stripped.rstrip().endswith("?")
    return f"{indent}pass" if is_magic else line


# -- a whole project --------------------------------------------------------------------


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _issue(path: Path, root: Path, kind: str, message: str) -> ScanIssue:
    return ScanIssue(path=_display_path(path, root), kind=kind, message=message)


def _should_skip_dir(path: Path, root: Path, config: Config, issues: list[ScanIssue]) -> bool:
    if matches_ignore(path, root, config.ignore_patterns):
        return True
    if path.is_symlink():
        try:
            resolved = path.resolve(strict=True)
        except OSError as exc:
            issues.append(_issue(path, root, "broken_symlink", f"Skipped broken symlink: {exc}"))
            return True
        if not is_relative_to(resolved, root):
            message = f"Skipped symlink escaping project root: {resolved}"
            issues.append(_issue(path, root, "symlink_escape", message))
        else:
            message = "Skipped folder symlink to avoid scanning in circles"
            issues.append(_issue(path, root, "symlink_skipped", message))
        return True
    return is_generated_folder(path)


def _resolve_scannable_file(
    path: Path, root: Path, config: Config, result: ScanResult
) -> Path | None:
    def skip(kind: str, message: str) -> None:
        result.skipped_files += 1
        result.issues.append(_issue(path, root, kind, message))

    if matches_ignore(path, root, config.ignore_patterns):
        skip("ignored_file", "Skipped ignored file")
        return None
    try:
        resolved = path.resolve(strict=True)
        size = resolved.stat().st_size
    except (OSError, RuntimeError) as exc:
        skip("unreadable_file", f"Skipped unreadable file: {exc}")
        return None
    if path.is_symlink() and config.symlink_policy == "skip":
        skip("symlink_skipped", "Skipped file symlink by policy")
        return None
    if not is_relative_to(resolved, root):
        skip("symlink_escape", f"Skipped symlink escaping project root: {resolved}")
        return None
    if not resolved.is_file():
        skip("unreadable_file", "Skipped, because it is not a normal file")
        return None
    factor = NOTEBOOK_SIZE_FACTOR if path.suffix == ".ipynb" else 1
    if size > config.max_file_size * factor:
        limit = config.max_file_size * factor
        skip("large_file", f"Skipped file larger than max_file_size ({limit} bytes)")
        return None
    return resolved


def python_files(root: Path, config: Config, result: ScanResult) -> Iterator[tuple[Path, Path]]:
    """Yield (path, resolved path) for every file that is safe to read, in a stable order."""
    for current_root, dirs, files in os.walk(root, followlinks=False):
        current = Path(current_root)
        dirs[:] = sorted(
            name
            for name in dirs
            if not _should_skip_dir(current / name, root, config, result.issues)
        )
        for filename in sorted(files):
            if filename.endswith((".py", ".ipynb")):
                resolved = _resolve_scannable_file(current / filename, root, config, result)
                if resolved is not None:
                    yield current / filename, resolved


def scope_for(path: Path, root: Path) -> str:
    relative = path.relative_to(root)
    name = relative.name
    in_dev_folder = any(part.lower() in _DEV_FOLDERS for part in relative.parts[:-1])
    is_test = name.startswith("test_") or name.endswith("_test.py")
    return DEV if in_dev_folder or is_test or name in _DEV_FILES else RUNTIME


def read_source(resolved: Path) -> str:
    """Decode like Python does: a coding comment first, otherwise UTF-8."""
    data = resolved.read_bytes()
    encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
    return data.decode(encoding)


def scan_file(path: Path, resolved: Path, root: Path, result: ScanResult) -> list[ImportUse]:
    display = _display_path(path, root)
    scope = scope_for(path, root)
    result.scanned_files += 1
    try:
        source = resolved.read_text("utf-8") if path.suffix == ".ipynb" else read_source(resolved)
        cells = list(notebook_cells(source)) if path.suffix == ".ipynb" else [(0, source)]
    except (SyntaxError, OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        result.issues.append(_issue(path, root, "parse_error", f"Could not read file: {exc}"))
        return []

    header = script_header(source) if path.suffix == ".py" else None
    if header is not None:
        result.script_headers[display] = header

    found: list[ImportUse] = []
    for cell, text in cells:
        try:
            uses = imports_in_source(text, display, scope)
        except SyntaxError as exc:
            where = f"cell {cell}, " if cell else ""
            message = f"{exc.msg} ({where}line {exc.lineno or '?'}); read its import lines only"
            result.issues.append(_issue(path, root, "parse_error", message))
            uses = imports_by_line(text, display, scope)
        if cell:  # A line number inside a cell means nothing in the .ipynb file itself.
            uses = [replace(use, file=f"{display}#cell{cell}") for use in uses]
        found += uses
    return found


def scan_python_project(project_path: str | Path, config: Config | None = None) -> ScanResult:
    """Scan a folder without executing project code."""
    root = resolve_root(Path(project_path))
    active_config = config or Config(project_root=root)
    result = ScanResult(root=str(root))
    for path, resolved in python_files(root, active_config, result):
        result.files.append(_display_path(path, root))
        result.imports += scan_file(path, resolved, root, result)

    files_by_module: dict[str, set[str]] = {}
    for use in result.imports:
        files_by_module.setdefault(use.module, set()).add(use.file)
    result.dependencies = [
        DependencyCandidate(
            name=module, import_name=module, source_files=sorted(files), reason="python import"
        )
        for module, files in sorted(files_by_module.items())
    ]
    return result
