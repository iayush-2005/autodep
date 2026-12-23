"""Read the dependencies a project has already declared. Every file is read as plain text."""

from __future__ import annotations

import ast
import configparser
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from autodep.core.models import DEV, RUNTIME, DeclaredDependency
from autodep.core.policy import is_relative_to
from autodep.core.validation import validate_dependency_spec
from autodep.names import canonical

_DEV_WORDS = re.compile(r"dev|test|lint|doc|ci|typing|format|check", re.IGNORECASE)
_NAME_AT_START = re.compile(r"\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")
_REQUIREMENT_GLOBS = ("*requirements*.txt", "*requirements*.in", "requirements/*.txt")
_MAX_FILE = 1024 * 1024


@dataclass
class Declarations:
    items: list[DeclaredDependency] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    incomplete: dict[str, str] = field(default_factory=dict)
    project_name: str = ""


def parse_requirement(
    text: str, file: str, line: int = 0, group: str = RUNTIME, locked: bool = False
) -> DeclaredDependency | None:
    """Understand one line such as ``flask[async]>=3 ; python_version > "3.9"``."""
    match = _NAME_AT_START.match(text)
    if match is None:
        return None
    name = match[1]
    body, _, marker = text.partition(";")
    body = body.strip()
    requirement: str | None = re.sub(r"\s+", "", body)
    manual = ""
    if "@" in body or "://" in body or "/" in body:
        requirement, manual = None, "it is declared with a direct URL or path"
    elif not validate_dependency_spec(requirement or "", allow_versions=True)[0]:
        requirement, manual = None, "its version rule could not be understood"
    return DeclaredDependency(
        name=name,
        file=file,
        line=line,
        group=group,
        requirement=requirement,
        manual=manual,
        conditional=bool(marker.strip()),
        locked=locked,
    )


def read_declarations(root: Path) -> Declarations:
    result = Declarations()
    seen: set[Path] = set()
    for reader, name in (
        (_read_pyproject, "pyproject.toml"),
        (_read_setup_cfg, "setup.cfg"),
        (_read_setup_py, "setup.py"),
        (_read_pipfile, "Pipfile"),
    ):
        text = _read(root / name, root)
        if text is not None:
            reader(text, name, root, result, seen)
    for pattern in _REQUIREMENT_GLOBS:
        for path in sorted(root.glob(pattern)):
            group = DEV if _DEV_WORDS.search(path.stem.replace("requirements", "")) else RUNTIME
            _read_requirements(path, root, group, result, seen)
    return result


def read_script_header(toml_text: str, file: str) -> tuple[list[DeclaredDependency], str]:
    """Return the dependencies in a PEP 723 header, and a problem description if any."""
    try:
        document = tomllib.loads(toml_text)
    except tomllib.TOMLDecodeError as exc:
        return [], f"the script header is not valid TOML: {exc}"
    items = [parse_requirement(text, file, 1) for text in _texts(document.get("dependencies"))]
    return [item for item in items if item], ""


# -- pyproject.toml ---------------------------------------------------------------------


def _read_pyproject(
    text: str, file: str, root: Path, result: Declarations, seen: set[Path]
) -> None:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        result.incomplete[file] = f"not valid TOML: {exc}"
        return
    project = _table(document, "project")
    result.project_name = str(project.get("name") or "")

    def add(entries: Iterable[str], group: str) -> None:
        for entry in entries:
            item = parse_requirement(entry, file, _line_of(text, entry), group)
            if item:
                result.items.append(item)

    add(_texts(project.get("dependencies")), RUNTIME)
    for extra, entries in _table(project, "optional-dependencies").items():
        add(_texts(entries), DEV if _DEV_WORDS.fullmatch(extra) else f"extra:{extra}")
    # [dependency-groups] may contain {include-group = "..."} tables. The groups they point
    # to are read anyway, so skipping the tables loses nothing.
    for entries in _table(document, "dependency-groups").values():
        add(_texts(entries), DEV)
    add(_texts(_table(document, "tool", "uv").get("dev-dependencies")), DEV)

    if "dependencies" in _texts(project.get("dynamic")):
        source = _table(document, "tool", "setuptools", "dynamic", "dependencies").get("file")
        names = [source] if isinstance(source, str) else _texts(source)
        for name in names:
            _read_requirements(root / name, root, RUNTIME, result, seen)
        if not names:
            result.incomplete[file] = "its dependencies are computed by the build tool"

    poetry = _table(document, "tool", "poetry")
    _read_name_table(poetry.get("dependencies"), RUNTIME, text, file, "poetry install", result)
    _read_name_table(poetry.get("dev-dependencies"), DEV, text, file, "poetry install", result)
    for group in _table(poetry, "group").values():
        entries = group.get("dependencies") if isinstance(group, dict) else None
        _read_name_table(entries, DEV, text, file, "poetry install", result)
    if project or poetry or "dependency-groups" in document:
        result.files.append(file)


def _read_name_table(
    table: Any, group: str, text: str, file: str, command: str, result: Declarations
) -> None:
    """Poetry and Pipenv: ``name = "^1.2"``. Their version rules are not standard ones."""
    if not isinstance(table, dict):
        return
    for name in table:
        if canonical(name) != "python":
            manual = f"its version rule belongs to another tool, so run: {command}"
            line = _line_of(text, name)
            result.items.append(DeclaredDependency(name, file, line, group, manual=manual))


def _read_pipfile(text: str, file: str, root: Path, result: Declarations, seen: set[Path]) -> None:
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        result.incomplete[file] = f"not valid TOML: {exc}"
        return
    result.files.append(file)
    _read_name_table(document.get("packages"), RUNTIME, text, file, "pipenv install", result)
    _read_name_table(document.get("dev-packages"), DEV, text, file, "pipenv install", result)


# -- setup.cfg and setup.py -------------------------------------------------------------


def _read_setup_cfg(
    text: str, file: str, root: Path, result: Declarations, seen: set[Path]
) -> None:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        result.incomplete[file] = f"could not be read: {exc}"
        return
    entries = [
        (RUNTIME, parser.get("options", "install_requires", fallback="")),
        *(
            (DEV if _DEV_WORDS.fullmatch(extra) else f"extra:{extra}", value)
            for extra, value in (
                parser.items("options.extras_require")
                if parser.has_section("options.extras_require")
                else []
            )
        ),
    ]
    for group, block in entries:
        for entry in filter(None, map(str.strip, block.splitlines())):
            item = parse_requirement(entry, file, _line_of(text, entry), group)
            if item:
                result.items.append(item)
                if file not in result.files:
                    result.files.append(file)


def _read_setup_py(text: str, file: str, root: Path, result: Declarations, seen: set[Path]) -> None:
    """Only literal lists can be read, because setup.py is never executed."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        result.incomplete[file] = "could not be parsed"
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.keyword) or node.arg != "install_requires":
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            result.incomplete[file] = "install_requires is computed by code, which is never run"
            continue
        result.files.append(file)
        for entry in _texts(list(value) if isinstance(value, (list, tuple)) else []):
            item = parse_requirement(entry, file, _line_of(text, entry))
            if item:
                result.items.append(item)


# -- requirements files -----------------------------------------------------------------


def _read_requirements(
    path: Path, root: Path, group: str, result: Declarations, seen: set[Path]
) -> None:
    text = _read(path, root)
    if text is None or path.resolve() in seen:
        return
    seen.add(path.resolve())
    file = path.resolve().relative_to(root.resolve()).as_posix()
    result.files.append(file)
    locked = "# via" in text or "autogenerated by" in text or "--hash=" in text
    for number, line in _logical_lines(text):
        include = re.match(r"(?:-r|--requirement)[\s=]+(\S+)", line)
        if include:
            _read_requirements(path.parent / include[1], root, group, result, seen)
        elif not line.startswith("-"):
            item = parse_requirement(re.split(r"\s--", line)[0], file, number, group, locked)
            if item:
                result.items.append(item)


def _logical_lines(text: str) -> Iterable[tuple[int, str]]:
    """Drop comments and join lines that end with a backslash."""
    pending, start = "", 0
    for number, raw in enumerate(text.splitlines(), start=1):
        line = re.sub(r"(^|\s)#.*$", "", raw).strip()
        start = start or number
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        if (pending + line).strip():
            yield start, (pending + line).strip()
        pending, start = "", 0


# -- helpers ----------------------------------------------------------------------------


def _read(path: Path, root: Path) -> str | None:
    try:
        if not path.is_file() or not is_relative_to(path, root) or path.stat().st_size > _MAX_FILE:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    # `pip freeze > requirements.txt` in Windows PowerShell writes UTF-16.
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return data.decode(encoding, errors="replace")


def _table(document: Any, *keys: str) -> dict[str, Any]:
    for key in keys:
        document = document.get(key) if isinstance(document, dict) else None
    return document if isinstance(document, dict) else {}


def _texts(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _line_of(text: str, entry: str) -> int:
    name = _NAME_AT_START.match(entry)
    pattern = re.compile(rf"(?:^|[\s\"'\[,]){re.escape(name[1] if name else entry)}(?![\w-])")
    lines = text.splitlines()
    exact = (number for number, line in enumerate(lines, start=1) if entry in line)
    by_name = (number for number, line in enumerate(lines, start=1) if pattern.search(line))
    return next(exact, None) or next(by_name, 0)
