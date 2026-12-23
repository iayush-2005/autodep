"""The interactive session: type commands or questions, approve every change.

`Session` holds the behaviour and can be tested without a terminal. `run_session` connects
it to the prompt box.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from rich.panel import Panel

from autodep import __version__, guard
from autodep.adapters.python_adapter import PythonAdapter
from autodep.ai import (
    LOCAL_URL,
    AIError,
    Assistant,
    from_environment,
    local_models,
    match_model,
    question_text,
)
from autodep.core.config import Config, ConfigError
from autodep.core.models import (
    AdapterResult,
    DependencyCandidate,
    Finding,
    ImportUse,
    ProjectAnalysisResult,
)
from autodep.core.orchestrator import Orchestrator
from autodep.import_utils import GUESS
from autodep.names import canonical, is_valid_name
from autodep.pypi import NetworkError, PyPIClient
from autodep.ui.console import ConsoleRenderer, count, escape

COMMANDS = {
    "/scan": "look at the project again",
    "/install": "install missing packages (asks first)",
    "/write": "add missing packages to your dependency file (asks first)",
    "/why": "/why NAME: where a package is used, and what PyPI says about it",
    "/allow": "/allow NAME: trust a package that was stopped, for this session",
    "/suggest": "ask the AI helper about unknown imports, then verify its answers",
    "/ai": "show the AI helper, or: /ai local (Ollama), /ai off",
    "/offline": "switch PyPI lookups off or on",
    "/help": "show these commands",
    "/quit": "leave (or press Ctrl-D)",
}

Ask = Callable[[str], bool]


@dataclass
class Session:
    root: Path
    config: Config
    ask: Ask
    renderer: ConsoleRenderer
    orchestrator: Orchestrator
    client_for: Callable[[Config], PyPIClient]
    assistant: Assistant | None = None
    analysis: ProjectAnalysisResult | None = None
    list_models: Callable[[], list[str]] = local_models
    models: list[str] = field(default_factory=list)
    _may_send: set[str] = field(default_factory=set)

    # -- what the screen shows ------------------------------------------------------------

    def banner(self) -> None:
        text = (
            f"[bold]autodep[/] {__version__}\n[dim]{escape(str(self.root))}[/]\n"
            "Type [cyan]/[/] for commands"
            + (", or ask a question" if self.assistant else "")
            + ". Nothing changes without your yes."
        )
        self.renderer.out.print(Panel(text, border_style="cyan", expand=False, padding=(0, 2)))

    def status_line(self) -> str:
        findings = self.findings
        errors = sum(item.severity == "error" for item in findings)
        problems = "no problems"
        if findings:
            warnings = count(len(findings) - errors, "warning")
            problems = f"{count(errors, 'error')}, {warnings}"
        helper = f"AI: {self.assistant.label}" if self.assistant else "AI off"
        network = "offline" if self.config.offline else "PyPI on"
        return f" {self.root.name}  ·  {problems}  ·  {network}  ·  {helper} "

    @property
    def _results(self) -> list[AdapterResult]:
        return self.analysis.adapter_results if self.analysis else []

    @property
    def findings(self) -> list[Finding]:
        return [item for result in self._results for item in result.findings]

    @property
    def package_names(self) -> list[str]:
        scans = [result.scan for result in self._results if result.scan]
        names = {item.name for scan in scans for item in scan.dependencies}
        return sorted(
            names | {item.name for scan in scans for item in scan.declared}, key=str.lower
        )

    # -- commands -------------------------------------------------------------------------

    def handle(self, line: str) -> bool:
        """Run one line of input. Returns False when the session should end."""
        text = line.strip()
        if not text:
            return True
        if not text.startswith("/"):
            if text.lower() in {"exit", "quit", "q"}:
                return False
            self._question(text)
            return True
        command, _, argument = text.partition(" ")
        if command in {"/quit", "/exit", "/q"}:
            return False
        actions: dict[str, Callable[[str], None]] = {
            "/scan": lambda _: self.scan(),
            "/install": lambda _: self._change(install=True),
            "/write": lambda _: self._change(install=False),
            "/why": self._why,
            "/allow": self._allow,
            "/suggest": lambda _: self._suggest(),
            "/ai": self._ai,
            "/offline": lambda _: self._toggle_offline(),
            "/help": lambda _: self._help(),
        }
        action = actions.get(command)
        if action is None:
            self.renderer.error(f"there is no command {command}; type /help to see them all")
        else:
            action(argument.strip())
        return True

    def _help(self) -> None:
        for name, text in COMMANDS.items():
            self.renderer.out.print(f"  [cyan]{name:<10}[/] {escape(text)}")

    def scan(self, show: bool = True) -> None:
        with self.renderer.status("Reading imports and checking packages"):
            self.analysis = self.orchestrator.analyze(self.root, self.config)
        if show:
            self.renderer.render_analysis(self.analysis, report_only=True)
            self._next_step()

    def _next_step(self) -> None:
        missing = any(result.check and result.check.missing for result in self._results)
        codes = {item.code for item in self.findings}
        tips = []
        if "AD001" in codes:
            tips.append("[cyan]/write[/] adds undeclared packages")
        if missing:
            tips.append("[cyan]/install[/] installs missing ones")
        if "AD006" in codes and self.assistant:
            tips.append("[cyan]/suggest[/] looks for unknown imports")
        if tips:
            self.renderer.out.print("[dim]next:[/] " + ", ".join(tips))

    def _change(self, install: bool) -> None:
        """Plan one kind of change, show it, ask, do it, and look again."""
        self.config.create_venv = install
        analysis = self.orchestrator.analyze(self.root, self.config, write=not install)
        for result in analysis.adapter_results:
            if not install:
                result.install_plan = None
            self.renderer.render_plan(result)
        plans = [result.install_plan for result in analysis.adapter_results if result.install_plan]
        writes = [item for result in analysis.adapter_results for item in result.write_plans]
        ready = any(plan.allowed and plan.commands for plan in plans)
        if not ready and not any(not item.problem for item in writes):
            if not plans and not writes:
                self.renderer.note("Nothing to install." if install else "Nothing to add.")
            return
        if not self.ask("Go ahead?"):
            self.renderer.note("Nothing was changed.")
            return
        with self.renderer.status("Working"):
            self.orchestrator.apply(analysis, self.config, install)
        self.renderer.render_outcome(analysis)
        self.scan(show=False)

    def _allow(self, name: str) -> None:
        if not is_valid_name(name):
            self.renderer.error("write one package name, for example: /allow some-package")
            return
        self.config.allow.append(name)
        self.renderer.note(f"{name} is trusted until you leave this session.")
        self.scan(show=False)

    def _toggle_offline(self) -> None:
        self.config.offline = not self.config.offline
        state = "off: only cached answers are used" if self.config.offline else "on"
        self.renderer.note(f"PyPI lookups are {state}.")

    def _why(self, name: str) -> None:
        key = canonical(name)
        out = self.renderer.out
        found = False
        for result in self._results:
            if result.scan is None:
                continue
            for item in result.scan.declared:
                if canonical(item.name) == key:
                    found = True
                    group = "" if item.group == "runtime" else f" ({item.group})"
                    out.print(f"  declared in {escape(f'{item.file}:{item.line}{group}')}")
            scripts = [item for unit in result.scan.scripts for item in unit.dependencies]
            for used in [*result.scan.dependencies, *scripts]:
                if canonical(used.name) == key:
                    found = True
                    for use in used.uses[:10]:
                        out.print(
                            f"  imported in {escape(f'{use.file}:{use.line}')} [dim]{use.scope}[/]"
                        )
        for finding in self.findings:
            if canonical(finding.package) == key:
                out.print(f"  {finding.code} {escape(finding.message)}")
        if not found:
            self.renderer.note(f"This project does not use {name or 'that'}. Try /why PACKAGE.")
            return
        if self.config.is_private(name):
            self.renderer.note("  marked private, so PyPI was not asked")
            return
        try:
            project = self.client_for(self.config).project(name)
        except NetworkError as exc:
            self.renderer.note(f"  PyPI: {exc}")
            return
        if project.exists:
            since = (
                f", first released {project.first_release[:10]}" if project.first_release else ""
            )
            out.print(f"  on PyPI: version {escape(project.latest)}{since}")

    # -- AI helper ------------------------------------------------------------------------

    def _ai(self, argument: str) -> None:
        words = argument.split()
        if words[:1] == ["off"]:
            self.assistant = None
        elif words[:1] == ["local"] and len(words) <= 2:
            if not self._use_local_model(words[1] if len(words) == 2 else ""):
                return
        elif words:
            self.renderer.error("use /ai, /ai local, /ai local NAME or /ai off")
            return
        if self.assistant:
            self.renderer.note(
                f"AI helper: {self.assistant.label}. It can explain and suggest, never install."
            )
        else:
            self.renderer.note(
                "AI helper: off. With Ollama on this computer, switch it on with /ai local.\n"
                "For another service, set AUTODEP_AI_URL, AUTODEP_AI_MODEL and AUTODEP_AI_KEY."
            )

    def _use_local_model(self, wanted: str) -> bool:
        """Switch to a model that really exists. Otherwise say what there is to choose from."""
        try:
            self.models = self.list_models()
        except AIError as exc:
            self.renderer.error(str(exc))
            return False
        if not self.models:
            self.renderer.error(
                "Ollama has no models yet. Choose a small one at https://ollama.com/library and "
                "download it with: ollama pull NAME"
            )
            return False
        if not wanted and len(self.models) == 1:
            wanted = self.models[0]
        found = match_model(wanted, self.models)
        if found is None:
            if wanted:
                self.renderer.error(f"Ollama has no model called {wanted}")
            self.renderer.note("Your models:")
            for name in self.models:
                self.renderer.note(f"  /ai local {name}")
            return False
        self.assistant = Assistant(LOCAL_URL, found)
        return True

    def _permitted(self, assistant: Assistant, text: str) -> bool:
        """Show what would leave the computer, and ask once per server."""
        if assistant.is_local or assistant.url in self._may_send:
            return True
        self.renderer.out.print(f"[yellow]This text will be sent to {escape(assistant.label)}:[/]")
        self.renderer.note(text)
        if self.ask("Send it, and similar text for the rest of this session?"):
            self._may_send.add(assistant.url)
            return True
        return False

    def _question(self, text: str) -> None:
        if self.assistant is None:
            self.renderer.note(
                "Questions need the AI helper, which is off. Type /ai to set it up, or /help."
            )
            return
        shown = [item for item in self.findings if not self.config.is_private(item.package)]
        if not self._permitted(self.assistant, question_text(text, shown)):
            return
        try:
            with self.renderer.status("Thinking"):
                answer = self.assistant.explain(text, shown)
            self.renderer.note(answer or "The model gave no answer.")
        except AIError as exc:
            self.renderer.error(str(exc))

    def _unknown_imports(self) -> dict[str, ImportUse]:
        unknown: dict[str, ImportUse] = {}
        for result in self._results:
            if result.scan is None:
                continue
            uses = [
                *result.scan.unresolved,
                *(u for s in result.scan.scripts for u in s.unresolved),
            ]
            stopped = {canonical(item.package) for item in result.findings if item.code == "AD004"}
            for item in result.scan.dependencies:
                if item.reason == GUESS and canonical(item.name) in stopped:
                    uses += item.uses[:1]
            for use in uses:
                if not self.config.is_private(use.module.split(".")[0]):
                    unknown.setdefault(use.full_name, use)
        return unknown

    def _suggest(self) -> None:
        if self.assistant is None:
            self._ai("")
            return
        unknown = self._unknown_imports()
        if not unknown:
            self.renderer.note("Every import is already matched to a package.")
            return
        if not self._permitted(self.assistant, "Import names: " + ", ".join(sorted(unknown))):
            return
        try:
            with self.renderer.status("Asking, then checking the answers on PyPI"):
                answers = self.assistant.suggest(list(unknown))
                verdicts = {name: self._vet_suggestion(name, pkg) for name, pkg in answers.items()}
        except AIError as exc:
            self.renderer.error(str(exc))
            return
        accepted = {}
        for name in sorted(unknown):
            verdict = verdicts.get(name)
            if verdict is None:
                self.renderer.out.print(f"  [dim]?[/] {escape(name)}: no suggestion")
            elif verdict.blocked:
                reason = f"{name}: {verdict.name} was refused, because {verdict.reason}"
                self.renderer.out.print(f"  [red]✗[/] {escape(reason)}")
            else:
                self.renderer.out.print(
                    f"  [green]✓[/] {escape(f'{name}: {verdict.name}')} (verified on PyPI)"
                )
                accepted[name] = verdict.name
        if accepted and self.ask("Use the verified names in this session?"):
            self.config.mapping |= accepted
            self.scan(show=False)
            self.renderer.note("Done. Use /write or /install next.")

    def _vet_suggestion(self, import_name: str, package: str) -> guard.Verdict:
        # GUESS makes the guard open the wheel's file list and look for this very import.
        candidate = DependencyCandidate(
            name=package, import_name=import_name, reason=GUESS, metadata={"imports": [import_name]}
        )
        if self.config.is_private(package):
            return guard.Verdict(package, guard.PRIVATE, "it matches a private name")
        verdict = guard.vet(candidate, self.client_for(self.config), self.config)
        if not verdict.blocked and not verdict.latest:
            return guard.Verdict(package, guard.UNCHECKED, "it could not be checked on PyPI")
        return verdict


def make_session(root: Path, config: Config, ask: Ask, renderer: ConsoleRenderer) -> Session:
    def client_for(active: Config) -> PyPIClient:
        return PyPIClient(offline=active.offline)

    try:
        assistant = from_environment()
    except AIError as exc:
        renderer.error(f"AI helper: {exc}")
        assistant = None
    renderer.in_session = True
    orchestrator = Orchestrator([PythonAdapter(client_for)])
    return Session(root, config, ask, renderer, orchestrator, client_for, assistant)


def run_session(root: Path, config: Config, renderer: ConsoleRenderer) -> int:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import CompleteEvent, Completer, Completion
    from prompt_toolkit.document import Document
    from prompt_toolkit.history import InMemoryHistory
    from prompt_toolkit.shortcuts import choice
    from prompt_toolkit.styles import Style

    def ask(question: str) -> bool:
        options = [(False, "No, change nothing"), (True, "Yes")]
        try:
            return choice(message=question, options=options, default=False)
        except (KeyboardInterrupt, EOFError):
            return False

    session = make_session(root, config, ask, renderer)

    class Commands(Completer):
        def get_completions(self, document: Document, event: CompleteEvent) -> Iterable[Completion]:
            text = document.text_before_cursor
            command, space, word = text.partition(" ")
            if not text.startswith("/"):
                return
            if not space:
                for name, help_text in COMMANDS.items():
                    if name.startswith(command):
                        yield Completion(name, -len(command), display_meta=help_text)
                return
            choices = {
                "/why": session.package_names,
                "/allow": session.package_names,
                "/ai": ["local", "off", *(f"local {name}" for name in session.models)],
            }
            for name in choices.get(command, []):
                if name.lower().startswith(word.lower()):
                    yield Completion(name, -len(word))

    colour = renderer.out.color_system is not None and "NO_COLOR" not in os.environ
    style = Style.from_dict(
        {"prompt": "ansicyan bold", "bottom-toolbar": "noreverse"} if colour else {}
    )
    prompt: PromptSession[str] = PromptSession(
        [("class:prompt", "› ")],
        completer=Commands(),
        complete_while_typing=True,
        # History stays in memory: questions may name private projects.
        history=InMemoryHistory(),
        bottom_toolbar=session.status_line,
        reserve_space_for_menu=len(COMMANDS),
        style=style,
        placeholder=[("class:placeholder ansibrightblack", "type / for commands")],
    )
    session.banner()
    line = "/scan"
    while True:
        try:
            if not session.handle(line):
                return 0
        except (ConfigError, OSError, ValueError) as exc:
            renderer.error(str(exc))
        except KeyboardInterrupt:
            renderer.note("Stopped.")
        while True:
            try:
                line = prompt.prompt()
                break
            except KeyboardInterrupt:  # Ctrl-C clears the line, Ctrl-D leaves
                continue
            except EOFError:
                return 0
