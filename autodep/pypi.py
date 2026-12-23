"""Read-only PyPI client with a disk cache. Standard library only.

It only ever asks PyPI for public information about package *names*. No source code, file
path or other project data leaves the computer.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autodep import __version__
from autodep.names import canonical, is_valid_name
from autodep.wheel import modules_from_paths

PYPI = "https://pypi.org"
FILES_HOST = "https://files.pythonhosted.org/"
CACHE_FORMAT = "v1"  # change this when the stored fields change
CACHE_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 15
ATTEMPTS = 2
MAX_BYTES = 64 * 1024 * 1024
WHEEL_TAIL = 64 * 1024
WHEEL_FORMAT = 2  # raise this when autodep.wheel starts to give different answers

# (url, headers) -> (status, body). Tests pass their own function here.
Fetch = Callable[[str, dict[str, str]], tuple[int, bytes]]


class NetworkError(Exception):
    """PyPI could not be reached, or we are offline and have no cached answer."""


@dataclass
class Vulnerability:
    id: str
    summary: str = ""
    fixed_in: list[str] = field(default_factory=list)
    link: str = ""


@dataclass
class Project:
    """The few facts about a PyPI project that autodep needs."""

    name: str
    exists: bool = True
    latest: str = ""
    first_release: str = ""  # ISO 8601, empty when nothing was ever uploaded
    status: str = "active"
    wheel_url: str = ""
    wheel_size: int = 0
    vulnerabilities: list[Vulnerability] = field(default_factory=list)

    def age_days(self, now: datetime | None = None) -> int | None:
        if not self.first_release:
            return None
        first = datetime.fromisoformat(self.first_release.replace("Z", "+00:00"))
        return ((now or datetime.now(UTC)) - first).days


def cache_dir() -> Path:
    override = os.environ.get("AUTODEP_CACHE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "autodep"
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches/autodep"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "autodep"


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def open_without_redirects(
    request: urllib.request.Request, timeout: int, direct: bool = False
) -> Any:
    """A redirect could carry a question or a key to a server nobody agreed to.

    ``direct`` also ignores proxy settings. Python would otherwise send even requests to
    this computer through the proxy, and "local" would not be local any more.
    """
    handlers: list[urllib.request.BaseHandler] = [_NoRedirects()]
    if direct:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(request, timeout=timeout)


def _urllib_fetch(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
    if not url.startswith(("https://pypi.org/", FILES_HOST)):
        raise NetworkError(f"refusing to contact {url}")
    request = urllib.request.Request(  # noqa: S310 - checked just above
        url, headers={"User-Agent": f"autodep/{__version__}", **headers}
    )
    for attempt in range(ATTEMPTS):
        try:
            with open_without_redirects(request, timeout=TIMEOUT_SECONDS) as response:
                body: bytes = response.read(MAX_BYTES + 1)
                status: int = response.status
            break
        except urllib.error.HTTPError as exc:
            return exc.code, b""
        except (OSError, ValueError) as exc:
            reason = getattr(exc, "reason", exc)
            # One slow answer is common on a busy connection. Other problems do not go away.
            slow = isinstance(reason, (TimeoutError, ConnectionError))
            if not slow or attempt == ATTEMPTS - 1:
                raise NetworkError(str(reason)) from exc
    if len(body) > MAX_BYTES:
        raise NetworkError("the answer from PyPI was too large")
    return status, body


class PyPIClient:
    def __init__(
        self,
        offline: bool = False,
        cache: Path | None = None,
        fetch: Fetch = _urllib_fetch,
    ) -> None:
        self.offline = offline
        self._cache = (cache if cache is not None else cache_dir()) / CACHE_FORMAT
        self._fetch = fetch

    # -- public questions -------------------------------------------------------------

    def project(self, name: str) -> Project:
        """Facts about a project. ``exists`` is False when PyPI has no such name."""
        key = canonical(name)
        if not is_valid_name(name):
            return Project(name=name, exists=False)
        data = self._cached(f"project-{key}", CACHE_SECONDS, lambda: self._load_project(key))
        return _project_from_dict(data)

    def vulnerabilities(self, name: str, version: str) -> list[Vulnerability]:
        """Known security problems in one exact version."""
        key = canonical(name)
        if not is_valid_name(name) or not is_valid_name(
            version.replace("+", "-").replace("!", "-")
        ):
            return []

        def load() -> dict[str, Any]:
            document = self._json(f"{PYPI}/pypi/{key}/{version}/json")
            return {"items": _vulnerabilities(document or {})}

        data = self._cached(f"version-{key}-{version}", CACHE_SECONDS, load)
        return [Vulnerability(**item) for item in data["items"]]

    def provided_modules(self, name: str) -> list[str] | None:
        """Import names inside the newest wheel, or None when there is no wheel to look in."""
        project = self.project(name)
        if not project.wheel_url:
            return None
        filename = project.wheel_url.rsplit("/", 1)[-1]

        def load() -> dict[str, Any]:
            return {"modules": self._read_wheel_index(project.wheel_url, project.wheel_size)}

        # A published file never changes, so this answer never goes stale.
        modules: list[str] = self._cached(f"wheel{WHEEL_FORMAT}-{filename}", None, load)["modules"]
        return modules

    def prefetch(self, names: Iterable[str]) -> None:
        """Warm the cache in parallel. Errors show up later, when the answer is needed."""

        def quiet(name: str) -> None:
            with contextlib.suppress(NetworkError):
                self.project(name)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(quiet, sorted(set(names))))

    # -- loading ----------------------------------------------------------------------

    def _load_project(self, key: str) -> dict[str, Any]:
        document = self._json(f"{PYPI}/pypi/{key}/json")
        if document is None:
            return asdict(Project(name=key, exists=False))
        uploads = [
            item["upload_time_iso_8601"]
            for files in (document.get("releases") or {}).values()
            for item in files
            if item.get("upload_time_iso_8601")
        ]
        info = document.get("info") or {}
        project = Project(
            name=str(info.get("name") or key),
            latest=str(info.get("version") or ""),
            first_release=min(uploads, default=""),
        )
        wheels = [item for item in document.get("urls") or [] if _is_wheel(item)]
        if wheels:
            smallest = min(wheels, key=lambda item: int(item.get("size") or 0))
            project.wheel_url = str(smallest["url"])
            project.wheel_size = int(smallest.get("size") or 0)
        project.vulnerabilities = [Vulnerability(**item) for item in _vulnerabilities(document)]
        simple = self._json(
            f"{PYPI}/simple/{key}/", {"Accept": "application/vnd.pypi.simple.v1+json"}
        )
        project.status = str(((simple or {}).get("project-status") or {}).get("status") or "active")
        return asdict(project)

    def _json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any] | None:
        status, body = self._fetch(url, headers or {"Accept": "application/json"})
        if status == 404:
            return None
        if status != 200:
            raise NetworkError(f"PyPI answered with HTTP {status}")
        try:
            document = json.loads(body)
        except ValueError as exc:
            raise NetworkError("PyPI sent an answer that is not JSON") from exc
        if not isinstance(document, dict):
            raise NetworkError("PyPI sent an unexpected answer")
        return document

    def _read_wheel_index(self, url: str, size: int) -> list[str]:
        """Download only the end of the wheel, where a zip file keeps its list of files."""
        start = max(0, size - WHEEL_TAIL)
        for _ in range(2):
            status, body = self._fetch(url, {"Range": f"bytes={start}-{size - 1}"})
            if status != 206:
                raise NetworkError(f"could not read part of the wheel (HTTP {status})")
            index_start = _zip_index_start(body, size)
            if index_start >= start:
                break
            start = index_start
        try:
            with zipfile.ZipFile(_Tail(body, size)) as archive:
                return modules_from_paths(archive.namelist())
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            raise NetworkError(f"could not read the wheel index: {exc}") from exc

    # -- cache ------------------------------------------------------------------------

    def _cached(
        self, key: str, max_age: int | None, load: Callable[[], dict[str, Any]]
    ) -> dict[str, Any]:
        path = self._cache / f"{key}.json"
        stored: dict[str, Any] | None = None
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            fresh = max_age is None or time.time() - path.stat().st_mtime < max_age
        except (OSError, ValueError):
            fresh = False
        if stored is not None and (fresh or self.offline):
            return stored
        if self.offline:
            raise NetworkError("offline, and there is no cached answer")
        data = load()
        self._store(path, data)
        return data

    def _store(self, path: Path, data: dict[str, Any]) -> None:
        # The cache is only a speed-up, so a read-only disk must not stop the run.
        with contextlib.suppress(OSError):
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream)
            Path(temporary).replace(path)


def _is_wheel(item: dict[str, Any]) -> bool:
    return (
        item.get("packagetype") == "bdist_wheel"
        and not item.get("yanked")
        and str(item.get("url", "")).startswith(FILES_HOST)
    )


def _vulnerabilities(document: dict[str, Any]) -> list[dict[str, Any]]:
    items = [
        {
            "id": next(
                (alias for alias in item.get("aliases") or [] if alias.startswith("CVE-")),
                str(item.get("id", "")),
            ),
            "summary": str(item.get("summary") or ""),
            "fixed_in": [str(version) for version in item.get("fixed_in") or []],
            "link": str(item.get("link") or ""),
        }
        for item in document.get("vulnerabilities") or []
        if not item.get("withdrawn")
    ]
    # Two databases often report the same problem.
    return list({item["id"]: item for item in items}.values())


def _project_from_dict(data: dict[str, Any]) -> Project:
    values = dict(data)
    values["vulnerabilities"] = [Vulnerability(**item) for item in values["vulnerabilities"]]
    return Project(**values)


def _zip_index_start(tail: bytes, size: int) -> int:
    """Read where the zip's list of files begins from the record at the very end."""
    record = tail.rfind(b"PK\x05\x06")
    if record < 0 or len(tail) - record < 22:
        raise NetworkError("the wheel is not a valid zip file")
    offset = int.from_bytes(tail[record + 16 : record + 20], "little")
    return offset if offset < size else 0


class _Tail(io.RawIOBase):
    """A read-only file whose beginning was never downloaded."""

    def __init__(self, data: bytes, size: int) -> None:
        self._data = data
        self._size = size
        self._start = size - len(data)
        self._position = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._position, io.SEEK_END: self._size}[whence]
        self._position = max(0, base + offset)
        return self._position

    def read(self, count: int = -1) -> bytes:
        if self._position < self._start:
            raise OSError("this part of the wheel was not downloaded")
        begin = self._position - self._start
        chunk = (
            self._data[begin:] if count is None or count < 0 else self._data[begin : begin + count]
        )
        self._position += len(chunk)
        return chunk
