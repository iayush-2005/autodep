"""Shared helpers. No test may touch the internet: sockets are blocked for every test."""

from __future__ import annotations

import io
import json
import socket
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from autodep.adapters.python_adapter import PythonAdapter
from autodep.core.config import Config
from autodep.core.orchestrator import Orchestrator
from autodep.pypi import FILES_HOST, NetworkError, PyPIClient


@dataclass
class FakePackage:
    name: str
    files: list[str] | None  # what the wheel contains; None means there is no wheel
    version: str = "1.0"
    age_days: int = 1000
    status: str = "active"
    vulnerable: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    empty: bool = False


class FakePyPI:
    """Behaves like the parts of PyPI that autodep uses, including partial downloads."""

    def __init__(self) -> None:
        self.packages: dict[str, FakePackage] = {}
        self.wheels: dict[str, bytes] = {}
        self.requests: list[str] = []
        self.down = False

    def add(self, name: str, *files: str, wheel: bool = True, **details: Any) -> FakePackage:
        package = FakePackage(name, list(files) if wheel else None, **details)
        self.packages[name] = package
        if wheel:
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for file in [*files, f"{name}-1.0.dist-info/METADATA"]:
                    archive.writestr(file, "x" * 50)
            self.wheels[f"{FILES_HOST}packages/{name}-1.0-py3-none-any.whl"] = buffer.getvalue()
        return package

    def fetch(self, url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        self.requests.append(url)
        if self.down:
            raise NetworkError("no internet")
        if url in self.wheels:
            start, end = headers["Range"].removeprefix("bytes=").split("-")
            return 206, self.wheels[url][int(start) : int(end) + 1]
        parts = url.removeprefix("https://pypi.org/").strip("/").split("/")
        package = self.packages.get(parts[1])
        if package is None:
            return 404, b""
        if parts[0] == "simple":
            return 200, json.dumps({"project-status": {"status": package.status}}).encode()
        version = parts[2] if len(parts) == 4 else package.version
        return 200, json.dumps(self._document(package, version)).encode()

    def _document(self, package: FakePackage, version: str) -> dict[str, Any]:
        uploaded = (datetime.now(UTC) - timedelta(days=package.age_days)).isoformat()
        url = f"{FILES_HOST}packages/{package.name}-1.0-py3-none-any.whl"
        wheel = {"packagetype": "bdist_wheel", "url": url, "size": len(self.wheels.get(url, b""))}
        return {
            "info": {"name": package.name, "version": package.version},
            "releases": {} if package.empty else {version: [{"upload_time_iso_8601": uploaded}]},
            "urls": [wheel] if package.files is not None else [],
            "vulnerabilities": package.vulnerable.get(version, []),
        }


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setenv("AUTODEP_CACHE_DIR", str(tmp_path_factory.mktemp("cache")))
    for name in ("VIRTUAL_ENV", "AUTODEP_AI_URL", "AUTODEP_AI_MODEL", "AUTODEP_AI_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def pypi() -> FakePyPI:
    fake = FakePyPI()
    for name, file in {
        "requests": "requests/__init__.py",
        "flask": "flask/__init__.py",
        "pyyaml": "yaml/__init__.py",
        "pillow": "PIL/__init__.py",
        "httpx": "httpx/__init__.py",
        "pytest": "pytest/__init__.py",
        "rich": "rich/__init__.py",
    }.items():
        fake.add(name, file)
    return fake


@pytest.fixture
def client(pypi: FakePyPI, tmp_path_factory: pytest.TempPathFactory) -> PyPIClient:
    return PyPIClient(cache=tmp_path_factory.mktemp("client"), fetch=pypi.fetch)


@pytest.fixture
def orchestrator(pypi: FakePyPI, tmp_path_factory: pytest.TempPathFactory) -> Orchestrator:
    cache = tmp_path_factory.mktemp("orchestrator")

    def client_for(config: Config) -> PyPIClient:
        return PyPIClient(offline=config.offline, cache=cache, fetch=pypi.fetch)

    return Orchestrator([PythonAdapter(client_for)])


MakeProject = Callable[[dict[str, str]], Path]


@pytest.fixture
def make_project(tmp_path: Path) -> MakeProject:
    def make(files: dict[str, str]) -> Path:
        root = tmp_path / "project"
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        return root

    return make


def fake_venv(root: Path, packages: dict[str, str]) -> Path:
    """A .venv that only exists as files. Its 'python' would fail if anything started it."""
    import sys

    venv = root / ".venv"
    site = venv / "lib/python3.13/site-packages"
    if sys.platform == "win32":
        site = venv / "Lib/site-packages"
    site.mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    scripts = venv / ("Scripts" if sys.platform == "win32" else "bin")
    scripts.mkdir()
    if sys.platform == "win32":
        (scripts / "python.exe").write_bytes(b"")
    else:
        (scripts / "python").symlink_to(sys.executable)
    for name, module in packages.items():
        info = site / f"{name}-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {name}\nVersion: 26.0\n", encoding="utf-8"
        )
        (info / "RECORD").write_text(f"{module}/__init__.py,,\n", encoding="utf-8")
    return venv
