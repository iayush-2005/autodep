from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from autodep.core.config import Config
from autodep.core.orchestrator import Orchestrator
from autodep.ui.console import ConsoleRenderer
from autodep.ui.json import render_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Autodep: Multi-language dependency manager")
    parser.add_argument("path", nargs="?", default=".", help="Project directory to scan")
    parser.add_argument("-f", "--force", action="store_true", help="Bypass venv-only install policy")
    parser.add_argument("--dry-run", action="store_true", help="Show the install plan without installing")
    parser.add_argument("--check-only", action="store_true", help="Scan and check dependencies without installing")
    parser.add_argument("--yes", action="store_true", help="Install without interactive confirmation")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    parser.add_argument("--no-color", action="store_true", help="Disable colored Rich output")
    return parser


def _has_missing_dependencies(analysis) -> bool:
    return any(
        adapter_result.check and adapter_result.check.missing
        for adapter_result in analysis.adapter_results
    )


def _has_install_failures(analysis) -> bool:
    return any(
        adapter_result.install_result and not adapter_result.install_result.success
        for adapter_result in analysis.adapter_results
    )


def _has_detection_error(analysis) -> bool:
    return not analysis.adapters


def _confirm_install() -> bool:
    try:
        response = input("Install the planned dependencies? (y/N) ").strip().lower()
    except EOFError:
        return False
    return response == "y"


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    renderer = ConsoleRenderer(no_color=args.no_color)

    project_path = Path(args.path).expanduser().resolve()
    if not project_path.is_dir():
        message = f"Path does not exist or is not a directory: {project_path}"
        if args.json:
            print(render_json({"error": message}))
        else:
            renderer.print(f"[bold red]{message}[/bold red]")
        return 1

    try:
        config = Config.load(project_path, overrides={"force": args.force})
        orchestrator = Orchestrator()
        analysis = orchestrator.analyze(
            project_path,
            config=config,
            dry_run=args.dry_run,
            check_only=args.check_only,
        )
    except Exception as exc:
        if args.json:
            print(render_json({"error": str(exc)}))
        else:
            renderer.print(f"[bold red]{exc}[/bold red]")
        return 1

    if _has_detection_error(analysis):
        if args.json:
            print(render_json(analysis))
        else:
            renderer.render_analysis(analysis)
        return 1

    should_install = _has_missing_dependencies(analysis) and not args.dry_run and not args.check_only

    if should_install:
        if args.json and not args.yes:
            should_install = False
        elif not args.yes:
            renderer.render_analysis(analysis)
            should_install = _confirm_install()

    if should_install:
        analysis = orchestrator.execute_install_plans(analysis, config)

    if args.json:
        print(render_json(analysis))
    else:
        if not should_install or args.yes:
            renderer.render_analysis(analysis)
        if _has_missing_dependencies(analysis) and not should_install:
            renderer.print("No installation performed.")

    return 1 if _has_install_failures(analysis) else 0


if __name__ == "__main__":
    sys.exit(main())
