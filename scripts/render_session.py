"""Rebuild docs/assets/session.svg from a real session on examples/broken_project.

    python scripts/render_session.py

It needs the network, because the answers come from PyPI.
"""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

from autodep.core.config import Config
from autodep.ui.console import ConsoleRenderer
from autodep.ui.session import make_session

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    renderer = ConsoleRenderer()
    out = Console(record=True, width=112, force_terminal=True, highlight=False)
    renderer.out = out

    def answer_no(question: str) -> bool:
        out.print(f"\n{question} [dim](y/N)[/] n")
        return False

    session = make_session(ROOT / "examples/broken_project", Config(), answer_no, renderer)
    session.scan(show=False)
    if session.analysis is None:
        return
    root, session.root = session.root, Path("~/broken-project")
    session.analysis.project_root = "~/broken-project"
    session.banner()
    session.root = root
    out.print()
    renderer.render_analysis(session.analysis, report_only=True)
    for line in ("/why httpx", "/write"):
        out.print(f"\n[bold cyan]›[/] {line}")
        session.handle(line)
    target = ROOT / "docs/assets/session.svg"
    target.write_text(out.export_svg(title="autodep"), encoding="utf-8")


if __name__ == "__main__":
    main()
