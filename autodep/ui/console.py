"""Text for people. Reports go to stdout; questions, progress and errors go to stderr."""

from __future__ import annotations

import difflib
import re
import shlex
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Literal

from rich.console import Console
from rich.markup import escape as escape_markup

from autodep.core.models import AdapterResult, Finding, ProjectAnalysisResult, WritePlan

_COLOURS = {"error": "red", "warning": "yellow"}
_MAX_NOTES = 10
_MAX_UNUSED = 3  # more than this in one file become a single entry


# Control characters could move the cursor or change the window title, and the direction marks
# could make one file name look like another.
_UNSAFE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)


def safe_text(text: str) -> str:
    """Make text from the scanned project or an AI model harmless to print."""
    return _UNSAFE.sub(lambda match: ascii(match[0])[1:-1], text)


def escape(text: str) -> str:
    return escape_markup(safe_text(text).replace("\n", "\\n"))


def _escape_lines(text: str) -> str:
    return escape_markup(safe_text(text))


def count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


class ConsoleRenderer:
    in_session = False

    def __init__(self, no_color: bool = False) -> None:
        # Paths and package names come from the scanned project, so everything that is not
        # our own text goes through escape().
        colour: Literal["auto"] | None = None if no_color else "auto"
        self.out = Console(color_system=colour, highlight=False, soft_wrap=True)
        self.err = Console(color_system=colour, highlight=False, soft_wrap=True, stderr=True)

    def note(self, text: str) -> None:
        self.out.print(_escape_lines(text))

    def error(self, text: str) -> None:
        self.err.print(f"[bold red]error[/]: {_escape_lines(text)}")

    def status(self, text: str) -> AbstractContextManager[object]:
        return self.err.status(text)

    # -- before anything is changed -------------------------------------------------------

    def render_analysis(self, analysis: ProjectAnalysisResult, report_only: bool = False) -> None:
        for issue in analysis.issues:
            if issue.severity == "error":
                self.error(f"{issue.message}: {issue.path}")
            else:
                self.out.print(f"[yellow]note[/]: {escape(issue.message)}")
        for result in analysis.adapter_results:
            self._summary(analysis, result)
            self._findings(result.findings)
            if not report_only:
                self.render_plan(result)
            self._scan_notes(result)

    def _summary(self, analysis: ProjectAnalysisResult, result: AdapterResult) -> None:
        scan, check = result.scan, result.check
        if scan is None or check is None:
            return
        total = len(
            {d.name for d in scan.dependencies}
            | {d.name for s in scan.scripts for d in s.dependencies}
        )
        parts = [count(scan.scanned_files, "file"), count(total, "package") + " used"]
        if scan.scripts and not scan.files:
            # A single script brings its own list, so what is installed does not matter.
            parts.append(f"{len(scan.scripts[0].declared)} listed in its header")
        elif result.environment:
            parts.append(f"{len(check.installed)} installed, {len(check.missing)} missing")
        else:
            parts.append("no .venv")
        self.out.print(f"[bold]{escape(analysis.project_root)}[/]  [dim]{' · '.join(parts)}[/]")

    def _findings(self, findings: list[Finding]) -> None:
        if not findings:
            self.out.print("[green]✓[/] every import matches the declared dependencies")
            return
        self.out.print()
        unused: dict[str, list[Finding]] = {}
        for item in findings:
            if item.code == "AD002":
                unused.setdefault(item.file, []).append(item)
        for item in findings:
            same = unused.get(item.file, []) if item.code == "AD002" else []
            if len(same) <= _MAX_UNUSED:
                self._finding(item, item.message, item.line, item.hint)
            elif item is same[0]:
                names = ", ".join(one.package for one in same)
                text = f"{len(same)} packages are declared but never imported: {names}"
                hint = 'needed later? Then keep them. Otherwise remove them or use "ignore"'
                self._finding(item, text, 0, hint)
        errors = sum(item.severity == "error" for item in findings)
        self.out.print()
        self.out.print(f"{count(errors, 'error')}, {count(len(findings) - errors, 'warning')}")

    def _finding(self, item: Finding, message: str, line: int, hint: str) -> None:
        colour = _COLOURS[item.severity]
        self.out.print(f"[{colour}]{item.code} {item.severity:<7}[/] {escape(message)}")
        place = f"{item.file}:{line}" if item.file and line else item.file
        if self.in_session:
            hint = hint.replace("run autodep --write", "use /write")
        details = "  ".join(filter(None, [place, hint and f"tip: {hint}"]))
        if details:
            self.out.print(f"              [dim]{escape(details)}[/]")

    def render_plan(self, result: AdapterResult) -> None:
        plan = result.install_plan
        if plan is not None:
            self.out.print()
            if plan.dependencies and plan.allowed:
                self.out.print(f"[bold]Install[/] into {escape(plan.target or '')}")
                for command in plan.commands:
                    self.out.print(f"  [cyan]$ {escape(shlex.join(command))}[/]")
                if plan.reason:
                    self.out.print(f"  [yellow]{escape(plan.reason)}[/]")
            elif plan.dependencies:
                names = ", ".join(plan.dependencies)
                self.out.print(f"[bold]Cannot install[/] {escape(names)}")
                self.out.print(f"  [yellow]{escape(plan.reason)}[/]")
            if plan.blocked:
                self.out.print("[bold red]Stopped[/] (add --allow NAME only if you are sure)")
                for name, reason in plan.blocked.items():
                    self.out.print(f"  {escape(name)}: {escape(reason)}")
            for name, reason in plan.rejected.items():
                self.out.print(f"  [red]rejected[/] {escape(name)}: {escape(reason)}")
        for item in result.write_plans:
            self._write_plan(item)

    def _write_plan(self, plan: WritePlan) -> None:
        self.out.print()
        if plan.problem:
            self.out.print(f"[bold]Cannot edit[/] {escape(plan.path)}: {escape(plan.problem)}")
            return
        self.out.print(f"[bold]{'Create' if plan.created else 'Edit'}[/] {escape(plan.path)}")
        lines = difflib.unified_diff(
            plan.before.splitlines(), plan.after.splitlines(), n=1, lineterm=""
        )
        for line in list(lines)[2:]:
            colour = {"+": "green", "-": "red"}.get(line[:1], "dim")
            self.out.print(f"  [{colour}]{escape(line)}[/]")

    def _scan_notes(self, result: AdapterResult) -> None:
        issues = result.scan.issues if result.scan else []
        if issues:
            self.out.print()
        for issue in issues[:_MAX_NOTES]:
            place = f"{issue.path}: " if issue.path else ""
            self.out.print(f"[yellow]note[/]: {escape(place + issue.message)}")
        if len(issues) > _MAX_NOTES:
            self.out.print(f"[dim]… and {len(issues) - _MAX_NOTES} more notes (see --json)[/]")

    # -- afterwards -----------------------------------------------------------------------

    def render_outcome(self, analysis: ProjectAnalysisResult) -> None:
        for result in analysis.adapter_results:
            done = result.install_result
            if done and done.success:
                self.out.print(f"[green]✓[/] installed {escape(', '.join(done.installed))}")
            elif done:
                self.error(f"the install failed, so no files were changed\n{done.message}")
            for plan in result.write_plans:
                if plan.written:
                    self.out.print(
                        f"[green]✓[/] {escape(plan.path)}: added {escape(', '.join(plan.added))}"
                    )
                    if plan.path.endswith(".py"):
                        self.out.print(f"  run it with [cyan]uv run {escape(plan.path)}[/]")
                    elif (Path(analysis.project_root) / "uv.lock").is_file():
                        self.out.print("  now run [cyan]uv lock[/] to update uv.lock")
                elif plan.problem and (not done or done.success):
                    self.error(f"{plan.path}: {plan.problem}")
