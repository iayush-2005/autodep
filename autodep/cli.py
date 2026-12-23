"""Command line: arguments, confirmation, output format and exit codes. No other logic."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from autodep import __version__
from autodep.core.config import INSTALLERS, Config, ConfigError
from autodep.core.models import ProjectAnalysisResult
from autodep.core.orchestrator import Orchestrator
from autodep.ui.ci import render_github, render_sarif
from autodep.ui.console import ConsoleRenderer
from autodep.ui.json import render_json

OK, PROBLEMS, USAGE = 0, 1, 2

EXAMPLES = """\
examples:
  autodep                     open the interactive session for this folder
  autodep .                   look at this folder once, show a plan, then ask
  autodep . --dry-run         only show the plan
  autodep . --write           also add missing packages to your dependency file
  autodep . --check           for CI: exit with 1 when something is wrong
  autodep script.py --write   put a script's dependencies in its header (PEP 723)

exit codes:
  0  fine      1  problems found, or an install failed      2  wrong usage or settings
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autodep",
        description="Autodep: find the packages your Python project really needs, safely.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("path", nargs="?", default=".", help="project folder, or a single .py file")
    parser.add_argument("--version", action="version", version=f"autodep {__version__}")

    what = parser.add_argument_group("what to do")
    what.add_argument("--dry-run", action="store_true", help="show the plan without doing it")
    what.add_argument("--check", action="store_true", help="report only; exit with 1 on problems")
    what.add_argument("--check-only", action="store_true", help="report only; always exit with 0")
    what.add_argument("--strict", action="store_true", help="with --check: warnings also count")
    what.add_argument("--write", action="store_true", help="add missing packages to your files")
    what.add_argument("--no-install", action="store_true", help="with --write: do not install")
    what.add_argument("--yes", action="store_true", help="do not ask for confirmation")

    how = parser.add_argument_group("installing")
    how.add_argument(
        "--installer", choices=INSTALLERS, default="auto", help="default: uv if present"
    )
    how.add_argument("--create-venv", action="store_true", help="make a .venv first if missing")
    how.add_argument(
        "--allow", action="append", default=[], metavar="PACKAGE", help="trust a stopped package"
    )
    how.add_argument("--allow-sdist", action="store_true", help="allow packages that must be built")
    how.add_argument(
        "-f", "--force", action="store_true", help="use the active environment, not .venv"
    )

    output = parser.add_argument_group("output")
    output.add_argument("--format", choices=("text", "json", "github", "sarif"), default="text")
    output.add_argument("--json", action="store_true", help="same as --format json")
    output.add_argument("--no-color", action="store_true", help="plain text without colours")
    output.add_argument("--offline", action="store_true", help="use only cached PyPI answers")
    return parser


def _confirm() -> bool:
    print("Go ahead? [y/N] ", end="", file=sys.stderr, flush=True)
    try:
        return input().strip().lower() in {"y", "yes"}
    except EOFError:
        print(file=sys.stderr)
        return False


def _has_work(analysis: ProjectAnalysisResult, install: bool) -> bool:
    for result in analysis.adapter_results:
        plan = result.install_plan
        if install and plan and plan.allowed and plan.commands:
            return True
        if any(not item.problem for item in result.write_plans):
            return True
    return False


def _exit_code(analysis: ProjectAnalysisResult, args: argparse.Namespace, did_work: bool) -> int:
    results = analysis.adapter_results
    if not analysis.adapters:
        return USAGE
    if args.check:
        severities = {"error", "warning"} if args.strict else {"error"}
        found = any(item.severity in severities for result in results for item in result.findings)
        return PROBLEMS if found else OK
    if any(result.install_result and not result.install_result.success for result in results):
        return PROBLEMS
    if (did_work or args.yes) and any(
        plan.problem for result in results for plan in result.write_plans
    ):
        return PROBLEMS
    # With --yes nobody reads the plan, so a plan that could not run must not look fine.
    plans = [result.install_plan for result in results if result.install_plan]
    unattended = args.yes and not args.dry_run and not args.check_only
    if unattended and any(not plan.allowed or plan.blocked for plan in plans):
        return PROBLEMS
    return OK


def _start_session(argv: list[str]) -> int:
    """Plain `autodep` in a terminal opens the interactive session."""
    from autodep.ui.session import run_session

    renderer = ConsoleRenderer(no_color="--no-color" in argv)
    root = Path.cwd().resolve()
    try:
        return run_session(root, Config.load(root), renderer)
    except (ConfigError, OSError) as exc:
        renderer.error(str(exc))
        return USAGE


def main(argv: list[str] | None = None, orchestrator: Orchestrator | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not set(argv) - {"--no-color"} and sys.stdin.isatty() and sys.stdout.isatty():
        return _start_session(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    output = "json" if args.json else args.format
    if output in {"github", "sarif"}:
        args.check = True
    report_only = args.check or args.check_only or args.dry_run
    if (args.check or args.check_only) and args.write:
        parser.error("--write changes files, so it cannot be used with --check or --check-only")
    if args.no_install and not args.write:
        parser.error("--no-install only makes sense together with --write")
    if args.strict and not args.check:
        parser.error("--strict only makes sense together with --check")

    renderer = ConsoleRenderer(no_color=args.no_color)

    def fail(message: str) -> int:
        if output == "json":
            print(render_json({"error": message}))
        else:
            renderer.error(message)
        return USAGE

    path = Path(args.path).expanduser()
    if not path.exists():
        return fail(f"There is no file or folder at {path}")
    path = path.resolve()
    script = path.name if path.is_file() else ""
    if script and path.suffix != ".py":
        return fail(f"{path.name} is not a Python file")
    root = path.parent if script else path

    try:
        config = Config.load(
            root,
            overrides={
                "force": args.force,
                "installer": args.installer,
                "offline": args.offline,
                "allow": args.allow,
                "allow_sdist": args.allow_sdist,
                "create_venv": args.create_venv,
            },
        )
        orchestrator = orchestrator or Orchestrator()
        with renderer.status("Reading imports and checking packages"):
            analysis = orchestrator.analyze(
                root, config, args.dry_run, args.check or args.check_only, args.write, script
            )
    except (ConfigError, OSError, ValueError) as exc:
        return fail(str(exc))

    if args.no_install:
        for result in analysis.adapter_results:
            result.install_plan = None

    if output == "text":
        renderer.render_analysis(analysis, args.check or args.check_only)

    install = not args.no_install
    approved = False
    if not report_only and _has_work(analysis, install):
        # In JSON mode nobody can answer a question, so only --yes counts.
        approved = args.yes or (output != "json" and _confirm())
        if approved:
            with renderer.status("Working"):
                orchestrator.apply(analysis, config, install)

    if output == "json":
        print(render_json(analysis))
    elif output == "github":
        print(render_github(analysis), end="")
    elif output == "sarif":
        print(render_sarif(analysis))
    elif approved:
        renderer.render_outcome(analysis)
    elif not report_only and _has_work(analysis, install):
        renderer.note("Nothing was changed.")
    return _exit_code(analysis, args, approved)


if __name__ == "__main__":
    sys.exit(main())
