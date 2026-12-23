from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from autodep import guard
from autodep.core.config import Config
from autodep.core.models import DependencyCandidate
from autodep.import_utils import GUESS, KNOWN
from autodep.pypi import NetworkError, PyPIClient, _urllib_fetch, cache_dir
from tests.conftest import FakePyPI

PROBLEM: dict[str, Any] = {"id": "PYSEC-1", "aliases": ["CVE-1"], "fixed_in": ["2.0", "10.0"]}


def candidate(name: str, reason: str = GUESS, requirement: str = "") -> DependencyCandidate:
    return DependencyCandidate(
        name, reason=reason, metadata={"imports": [name]}, requirement=requirement or None
    )


def vet(client: PyPIClient, item: DependencyCandidate, **settings: Any) -> guard.Verdict:
    return guard.vet(item, client, Config(**settings))


def test_a_normal_package_passes(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.add("goodlib", "goodlib/__init__.py")
    verdict = vet(client, candidate("goodlib"))
    assert not verdict.blocked
    assert verdict.latest == "1.0"


@pytest.mark.parametrize(
    ("details", "words"),
    [
        ({"age_days": 3}, "only 3 days ago"),
        ({"status": "quarantined"}, "possible malware"),
        ({"empty": True}, "has no files"),
        ({"wheel": False}, "no wheel"),
    ],
)
def test_suspicious_packages_are_stopped(
    pypi: FakePyPI, client: PyPIClient, details: dict[str, Any], words: str
) -> None:
    pypi.add("oddlib", "oddlib/__init__.py", **details)
    verdict = vet(client, candidate("oddlib"))
    assert verdict.kind == guard.SUSPICIOUS
    assert words in verdict.reason
    assert not vet(client, candidate("oddlib"), allow=["OddLib"]).blocked


def test_a_missing_package_suggests_the_real_one(client: PyPIClient) -> None:
    verdict = vet(client, candidate("reqeusts"))
    assert "did you mean requests?" in verdict.reason


def test_a_package_with_other_contents_is_stopped(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.add("wrongthing", "googlesearch/__init__.py")
    assert "provides googlesearch, not wrongthing" in vet(client, candidate("wrongthing")).reason
    # The user wrote this name down on purpose, so the contents are not questioned.
    assert not vet(client, candidate("wrongthing", "declared")).blocked


def test_lookalikes(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.add("requestz", "requestz/__init__.py", age_days=2000)
    assert "one typo away from requests" in vet(client, candidate("requestz")).reason
    assert not vet(client, candidate("requestz", "declared")).blocked
    pypi.add("numpyy", "numpyy/__init__.py", age_days=90)
    assert vet(client, candidate("numpyy", "declared")).blocked


def test_known_vulnerabilities(pypi: FakePyPI, client: PyPIClient) -> None:
    twin = {**PROBLEM, "id": "GHSA-1"}
    withdrawn = {**PROBLEM, "id": "X", "aliases": [], "withdrawn": "2026-01-01"}
    pypi.add(
        "mylib", "mylib/__init__.py", version="3.0", vulnerable={"1.0": [PROBLEM, twin, withdrawn]}
    )
    assert not vet(client, candidate("mylib", KNOWN)).blocked
    verdict = vet(client, candidate("mylib", KNOWN, "mylib==1.0"))
    assert verdict.kind == guard.VULNERABLE
    assert "a known security problem (CVE-1; fixed in 10.0)" in verdict.reason
    # With a range, the final version is not known yet.
    assert not vet(client, candidate("mylib", KNOWN, "mylib<2")).blocked


def test_vulnerable_newest_version(pypi: FakePyPI, client: PyPIClient) -> None:
    problems = [{"id": f"P-{number}"} for number in range(5)]
    pypi.add("mylib", "mylib/__init__.py", vulnerable={"1.0": problems})
    verdict = vet(client, candidate("mylib", KNOWN))
    # There is no better version to choose, so this warns instead of leaving the user stuck.
    assert not verdict.blocked
    expected = "5 known security problems (P-0, P-1, P-2 and 2 more; no fixed version yet)"
    assert expected in verdict.warning
    assert not vet(client, candidate("mylib", KNOWN), allow=["mylib"]).warning


@pytest.mark.parametrize(
    ("requirement", "pin"),
    [
        ("a==1.0", "1.0"),
        ("a[x]==2", "2"),
        ("a==1.*", ""),
        ("a>=1,==1.2", ""),
        ("a", ""),
        (None, ""),
    ],
)
def test_pinned_version(requirement: str | None, pin: str) -> None:
    assert guard.pinned_version(requirement) == pin


def test_offline(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.down = True
    assert vet(client, candidate("goodlib")).kind == guard.UNCHECKED
    assert not vet(client, candidate("requests", KNOWN)).blocked  # popular names are not made up


def test_private_names_are_never_sent_anywhere(pypi: FakePyPI, client: PyPIClient) -> None:
    config = Config(private=["acme-*"])
    items = [candidate("acme_billing"), candidate("goodlib")]
    verdicts = guard.vet_all(items, client, config)
    assert verdicts["acme-billing"].kind == guard.PRIVATE
    assert pypi.requests
    assert not any("acme" in url for url in pypi.requests)


def test_cache(pypi: FakePyPI, tmp_path: Path) -> None:
    pypi.add("mylib", "mylib/__init__.py")
    online = PyPIClient(cache=tmp_path, fetch=pypi.fetch)
    assert online.provided_modules("mylib") == ["mylib"]
    count = len(pypi.requests)
    assert online.provided_modules("MyLib") == ["mylib"]
    offline = PyPIClient(cache=tmp_path, fetch=pypi.fetch, offline=True)
    assert offline.project("mylib").latest == "1.0"
    assert len(pypi.requests) == count
    with pytest.raises(NetworkError):
        offline.project("other")
    for file in tmp_path.rglob("project-mylib.json"):
        file.write_text("{broken", encoding="utf-8")
    assert online.project("mylib").exists


def test_an_unwritable_cache_is_harmless(pypi: FakePyPI, tmp_path: Path) -> None:
    (tmp_path / "file").write_text("", encoding="utf-8")
    client = PyPIClient(cache=tmp_path / "file", fetch=pypi.fetch)
    assert client.project("requests").exists


@pytest.mark.parametrize("answer", [(500, b""), (200, b"<html>"), (200, b"[]")])
def test_strange_answers_from_pypi(tmp_path: Path, answer: tuple[int, bytes]) -> None:
    client = PyPIClient(cache=tmp_path, fetch=lambda url, headers: answer)
    with pytest.raises(NetworkError):
        client.project("requests")


def test_damaged_wheels(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.add("mylib", "mylib/__init__.py")
    url = next(url for url in pypi.wheels if "/mylib-" in url)
    pypi.wheels[url] = b"not a zip" * 5
    with pytest.raises(NetworkError):
        client.provided_modules("mylib")


def test_a_large_wheel_index_is_fetched_in_two_steps(pypi: FakePyPI, client: PyPIClient) -> None:
    pypi.add("huge", "huge/__init__.py", *(f"huge/data/{'x' * 80}{n}.txt" for n in range(1500)))
    assert client.provided_modules("huge") == ["huge"]
    assert sum(url.endswith(".whl") for url in pypi.requests) == 2


def test_strange_names_never_reach_the_network(pypi: FakePyPI, client: PyPIClient) -> None:
    assert not client.project("../../admin").exists
    assert client.vulnerabilities("a/b", "1") == []
    assert client.vulnerabilities("a", "1/../x") == []
    assert pypi.requests == []


def test_only_pypi_is_ever_contacted() -> None:
    for url in ("https://evil.example/", "http://pypi.org/", "file:///etc/passwd"):
        with pytest.raises(NetworkError, match="refusing"):
            _urllib_fetch(url, {})


def test_cache_folder_follows_the_system(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTODEP_CACHE_DIR")
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", "/x")
    assert cache_dir() == Path("/x/autodep")
    monkeypatch.setattr("sys.platform", "darwin")
    assert cache_dir().parts[-3:] == ("Library", "Caches", "autodep")
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", "/local")
    assert cache_dir() == Path("/local/autodep")


@pytest.mark.parametrize(
    ("error", "calls"), [(TimeoutError("slow"), 2), (OSError("no such host"), 1)]
)
def test_only_slow_answers_are_asked_again(
    monkeypatch: pytest.MonkeyPatch, error: OSError, calls: int
) -> None:
    seen: list[str] = []

    def fail(request: Any, timeout: int) -> None:
        seen.append(request.full_url)
        raise error

    monkeypatch.setattr("autodep.pypi.open_without_redirects", fail)
    with pytest.raises(NetworkError):
        _urllib_fetch("https://pypi.org/simple/x/", {})
    assert len(seen) == calls
