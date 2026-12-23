from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from autodep import ai
from autodep.ai import AIError, Assistant, from_environment, question_text
from autodep.core.config import Config
from autodep.core.models import Finding
from autodep.core.orchestrator import Orchestrator
from autodep.pypi import PyPIClient
from autodep.ui.console import ConsoleRenderer
from autodep.ui.session import COMMANDS, Session, make_session
from tests.conftest import FakePyPI, MakeProject


class FakeModel:
    """Stands in for an AI server and remembers everything it was sent."""

    def __init__(self, answer: str = "Because.", status: int = 200) -> None:
        self.answer, self.status = answer, status
        self.sent: list[tuple[str, dict[str, str], str]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes) -> tuple[int, bytes]:
        self.sent.append((url, headers, body.decode()))
        return self.status, json.dumps(
            {"choices": [{"message": {"content": self.answer}}]}
        ).encode()


StartSession = Callable[..., Session]


@pytest.fixture
def start(
    make_project: MakeProject, orchestrator: Orchestrator, pypi: FakePyPI, tmp_path: Path
) -> StartSession:
    def make(files: dict[str, str], answers: list[bool] | None = None, **settings: Any) -> Session:
        replies = iter(answers or [])
        config = Config(**settings)
        session = Session(
            make_project(files),
            config,
            lambda question: next(replies),
            ConsoleRenderer(no_color=True),
            orchestrator,
            lambda active: PyPIClient(
                cache=tmp_path / "c", fetch=pypi.fetch, offline=active.offline
            ),
        )
        session.scan(show=False)
        return session

    return make


def test_commands(start: StartSession, capsys: pytest.CaptureFixture[str]) -> None:
    session = start({"app.py": "import requests", "requirements.txt": "rich  # x\n"})
    session.banner()
    for line in (
        "",
        "/help",
        "/scan",
        "/ai",
        "/offline",
        "/why requests",
        "/why rich",
        "/why nope",
    ):
        assert session.handle(line)
    out = capsys.readouterr().out
    assert all(name in out for name in COMMANDS)
    assert "imported in app.py:1" in out
    assert "declared in requirements.txt:1" in out
    assert "does not use nope" in out
    assert "1 error, 1 warning" in session.status_line()
    assert "offline" in session.status_line()
    assert session.package_names == ["requests", "rich"]
    assert session.handle("/nonsense")
    assert "no command /nonsense" in capsys.readouterr().err
    assert not session.handle("/quit")
    assert not session.handle("exit")


def test_changes_need_a_yes(start: StartSession) -> None:
    session = start({"app.py": "import requests"}, [False, True])
    target = session.root / "requirements.txt"
    session.handle("/write")
    assert not target.exists()
    session.handle("/write")
    assert target.read_text("utf-8") == "requests>=1.0\n"
    assert session.findings == []  # the project was read again
    session.handle("/write")  # nothing left to do, so nothing is asked


def test_install_offers_to_create_the_environment(
    start: StartSession, capsys: pytest.CaptureFixture[str]
) -> None:
    session = start({"app.py": "import requests"}, [False])
    session.handle("/install")
    out = capsys.readouterr().out
    assert "venv" in out
    assert "Nothing was changed" in out


def test_allow(start: StartSession, pypi: FakePyPI, capsys: pytest.CaptureFixture[str]) -> None:
    pypi.add("freshlib", "freshlib/__init__.py", age_days=1)
    session = start({"app.py": "import freshlib"})
    assert [item.code for item in session.findings] == ["AD004"]
    session.handle("/allow -x")
    session.handle("/allow freshlib")
    assert [item.code for item in session.findings] == ["AD001"]


def test_why_does_not_ask_pypi_about_private_names(start: StartSession, pypi: FakePyPI) -> None:
    session = start({"app.py": "import acme_core"}, private=["acme-*"])
    session.handle("/why acme_core")
    assert not any("acme" in url for url in pypi.requests)


# -- AI helper --------------------------------------------------------------------------


def test_ai_is_off_by_default(start: StartSession, capsys: pytest.CaptureFixture[str]) -> None:
    assert from_environment() is None
    session = start({"app.py": "import google.generativeai"})
    session.handle("what is this?")
    session.handle("/suggest")
    assert "off" in capsys.readouterr().out


def test_ai_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AUTODEP_AI_MODEL", "m")
    helper = from_environment()
    assert helper is not None
    assert helper.is_local
    for url in ("http://example.com/v1", "ftp://x", "nonsense", "file:///etc/passwd"):
        monkeypatch.setenv("AUTODEP_AI_URL", url)
        with pytest.raises(AIError):
            from_environment()
    session = make_session(tmp_path, Config(), lambda _: False, ConsoleRenderer())
    assert session.assistant is None  # a wrong address must not stop autodep
    with pytest.raises(AIError, match="model"):
        Assistant("https://x.example/v1", "")


def test_local_questions_ignore_the_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    class Stop(Exception):
        pass

    def record(*handlers: object) -> None:
        seen.append([type(handler).__name__ for handler in handlers])
        raise Stop

    monkeypatch.setattr("autodep.pypi.urllib.request.build_opener", record)
    for url in (ai.LOCAL_URL, "https://ai.example/v1"):
        with pytest.raises(Stop):
            Assistant(url, "m").explain("x", [])
    assert "ProxyHandler" in seen[0]
    assert "ProxyHandler" not in seen[1]


def test_the_key_never_shows_up(monkeypatch: pytest.MonkeyPatch) -> None:
    helper = Assistant("https://ai.example/v1", "m", "sk-secret")
    assert "sk-secret" not in f"{helper!r} {helper} {helper.label}"


def test_questions_send_only_the_report(
    start: StartSession, capsys: pytest.CaptureFixture[str]
) -> None:
    session = start(
        {"secret_folder/app.py": "import requests, acme_core\npassword = 'hunter2'"},
        [False, True],
        private=["acme-*"],
    )
    model = FakeModel("It is [bold]missing[/bold].")
    session.assistant = Assistant("https://ai.example/v1", "m", "key", model)
    session.handle("why?")
    assert model.sent == []  # the first answer was no
    session.handle("why?")
    session.handle("and now?")  # not asked again in this session
    assert len(model.sent) == 2
    url, headers, body = model.sent[0]
    assert url == "https://ai.example/v1/chat/completions"
    assert headers["Authorization"] == "Bearer key"
    assert "requests is imported" in body
    for private in ("hunter2", "secret_folder", "app.py", "acme", str(session.root)):
        assert private not in body
    out = capsys.readouterr().out
    assert "This text will be sent to m on ai.example" in out
    assert "It is [bold]missing[/bold]." in out  # shown as plain text


def test_suggestions_are_verified(
    start: StartSession, pypi: FakePyPI, capsys: pytest.CaptureFixture[str]
) -> None:
    pypi.add("real-genai", "google/newthing/__init__.py")
    pypi.add("wrong-one", "other/__init__.py")
    source = "import google.newthing\nimport google.invented\nimport google.mismatch\nimport google.unsure"
    session = start({"app.py": source}, [True])
    answers = {
        "google.newthing": "real-genai",
        "google.invented": "does-not-exist",
        "google.mismatch": "wrong-one",
        "google.unsure": None,
        "not.asked": "requests",
    }
    model = FakeModel("Sure! " + json.dumps(answers))
    session.assistant = Assistant(ai.LOCAL_URL, "m", post=model)
    session.handle("/suggest")
    out = capsys.readouterr().out
    assert "✓ google.newthing: real-genai" in out
    assert "no package with this name" in out
    assert "provides other, not google.mismatch" in out
    assert "google.unsure: no suggestion" in out
    assert "not.asked" not in out
    assert session.config.mapping == {"google.newthing": "real-genai"}
    assert ("AD001", "real-genai") in [(item.code, item.package) for item in session.findings]


def test_ai_commands(start: StartSession) -> None:
    session = start({"app.py": ""})
    session.handle("/ai local llama")
    assert session.assistant is not None
    assert "llama on this computer" in session.status_line()
    session.handle("/ai wrong words here")
    session.handle("/suggest")  # nothing unknown, so the model is not contacted
    session.handle("/ai off")
    assert session.assistant is None


@pytest.mark.parametrize("answer", ["no json", "{bad}", "[1]"])
def test_unusable_suggestions(answer: str) -> None:
    with pytest.raises(AIError):
        Assistant(ai.LOCAL_URL, "m", post=FakeModel(answer)).suggest(["a"])


def test_unusable_servers(start: StartSession, capsys: pytest.CaptureFixture[str]) -> None:
    session = start({"app.py": "import google.x"})
    session.assistant = Assistant(ai.LOCAL_URL, "m", post=FakeModel(status=500))
    session.handle("hello")
    session.handle("/suggest")
    assert capsys.readouterr().err.count("HTTP 500") == 2
    with pytest.raises(AIError, match="does not understand"):
        Assistant(ai.LOCAL_URL, "m", post=lambda *_: (200, b"{}")).explain("x", [])


def test_question_text_has_no_paths() -> None:
    finding = Finding("AD001", "x is imported", "x", file="secret/place.py", line=3)
    text = question_text("q" * 9999, [finding])
    assert "secret" not in text
    assert len(text) < 2200
