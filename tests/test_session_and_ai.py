from __future__ import annotations

import json
import sys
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
from autodep.ui.session import COMMANDS, Session, make_session, run_session
from tests.conftest import FakePyPI, MakeProject


class FakeModel:
    """Stands in for an AI server and remembers everything it was sent."""

    def __init__(self, answer: str = "Because.", status: int = 200) -> None:
        self.answer, self.status = answer, status
        self.sent: list[tuple[str, dict[str, str], str]] = []

    def __call__(self, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
        self.sent.append((url, headers, (body or b"").decode()))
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


def test_choosing_a_local_model(start: StartSession, capsys: pytest.CaptureFixture[str]) -> None:
    session = start({"app.py": ""})
    session.list_models = lambda: ["llama:latest", "tiny:1b"]
    session.handle("/ai local")
    assert session.assistant is None
    assert "/ai local tiny:1b" in capsys.readouterr().out
    session.handle("/ai local model")
    assert session.assistant is None
    assert "no model called model" in capsys.readouterr().err
    session.handle("/ai local llama")
    assert session.assistant is not None
    assert session.assistant.model == "llama:latest"
    assert "llama:latest on this computer" in session.status_line()
    session.handle("/ai wrong words here")
    session.handle("/suggest")  # nothing unknown, so the model is not contacted
    session.handle("/ai off")
    assert session.assistant is None
    session.list_models = lambda: ["only:1b"]
    session.handle("/ai local")
    assert session.assistant is not None


def test_no_local_models(start: StartSession, capsys: pytest.CaptureFixture[str]) -> None:
    def stopped() -> list[str]:
        raise AIError("Ollama is not running")

    session = start({"app.py": ""})
    session.list_models = stopped
    session.handle("/ai local")
    session.list_models = list
    session.handle("/ai local x")
    assert session.assistant is None
    err = capsys.readouterr().err
    assert "not running" in err
    assert "ollama pull" in err


def test_listing_models() -> None:
    def answer(status: int, body: bytes) -> ai.Post:
        return lambda url, headers, sent: (status, body)

    assert ai.local_models(answer(200, b'{"data": [{"id": "b"}, {"id": "a"}]}')) == ["a", "b"]
    assert ai.local_models(answer(200, b'{"data": null}')) == []
    for post in (answer(500, b""), answer(200, b"[]"), answer(200, b"<html>")):
        with pytest.raises(AIError):
            ai.local_models(post)

    def refused(url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
        raise AIError("connection refused")

    with pytest.raises(AIError, match="ollama serve"):
        ai.local_models(refused)


def test_cloud_models_do_not_count_as_local(start: StartSession) -> None:
    model = FakeModel()
    helper = Assistant(ai.LOCAL_URL, "big:120b-cloud", post=model)
    assert not helper.is_local
    assert "Ollama's cloud" in helper.label
    session = start({"app.py": "import requests"}, [False])
    session.assistant = helper
    session.handle("why?")  # asks first, and the answer is no
    assert model.sent == []


@pytest.mark.parametrize(("status", "words"), [(404, "know the model m"), (401, "the key")])
def test_server_errors_are_explained(status: int, words: str) -> None:
    with pytest.raises(AIError, match=words):
        Assistant(ai.LOCAL_URL, "m", post=FakeModel(status=status)).explain("x", [])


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


# -- the real prompt, driven by key presses ---------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX terminal input")
def test_the_prompt_itself(
    make_project: MakeProject, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    root = make_project({"app.py": "import requests"})
    target = root / "requirements.txt"
    seen: list[bool] = []
    change = Session._change

    def watched(self: Session, install: bool) -> None:
        change(self, install)
        seen.append(target.exists())

    monkeypatch.setattr(Session, "_change", watched)
    down = "\x1b[B"
    keys = [
        "/nonsense\r",
        "typed by mistake\x03",  # Ctrl-C clears the line
        "/write\r", "\r",  # the first choice is No
        "/write\r", down + "\r",  # the second is Yes
        "/why requests\r",
        "\x04",  # Ctrl-D leaves
    ]  # fmt: skip
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        for key in keys:
            pipe.send_text(key)
        code = run_session(root, Config(offline=True), ConsoleRenderer(no_color=True))
    captured = capsys.readouterr()
    assert code == 0
    assert seen == [False, True]
    assert target.read_text("utf-8") == "requests\n"
    assert "no command /nonsense" in captured.err
    assert "imported in app.py:1" in captured.out
