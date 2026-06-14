from __future__ import annotations

from typing import Iterable

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    RICH_AVAILABLE = True
except ImportError:
    Console = None
    Panel = None
    Table = None
    RICH_AVAILABLE = False

from autodep.core.models import DependencyCandidate, ProjectAnalysisResult


def _dependency_names(dependencies: Iterable[DependencyCandidate]) -> list:
    return [dependency.name for dependency in dependencies]


class ConsoleRenderer:
    def __init__(self, no_color: bool = False) -> None:
        self.rich = RICH_AVAILABLE
        self.console = Console(no_color=no_color) if RICH_AVAILABLE else None

    def print(self, message: str) -> None:
        if self.rich:
            self.console.print(message)
        else:
            print(message)

    def render_analysis(self, analysis: ProjectAnalysisResult) -> None:
        if self.rich:
            self._render_rich_analysis(analysis)
        else:
            self._render_plain_analysis(analysis)

    def _render_rich_analysis(self, analysis: ProjectAnalysisResult) -> None:
        summary = Table.grid(padding=(0, 2))
        summary.add_column(style="bold")
        summary.add_column()
        summary.add_row("Project root", analysis.project_root)
        summary.add_row("Detected adapters", ", ".join(analysis.adapters) or "none")
        summary.add_row("Active project venv", analysis.active_venv or "none")
        summary.add_row("Current interpreter", analysis.interpreter)
        self.console.print(Panel(summary, title="autodep", expand=False))

        for adapter_result in analysis.adapter_results:
            scan = adapter_result.scan
            check = adapter_result.check
            plan = adapter_result.install_plan
            table = Table(title=f"{adapter_result.adapter} analysis")
            table.add_column("Metric")
            table.add_column("Value")
            if scan:
                table.add_row("Scanned files", str(scan.scanned_files))
                table.add_row("Skipped files", str(scan.skipped_files))
                table.add_row("Parse errors", str(scan.parse_error_count))
            if check:
                table.add_row("Installed dependencies", str(len(check.installed)))
                table.add_row("Missing dependencies", str(len(check.missing)))
            if plan:
                table.add_row("Rejected unsafe dependencies", str(len(plan.rejected)))
                table.add_row("Install allowed", "yes" if plan.allowed else "no")
                table.add_row("Target venv", plan.target or "unknown")
                table.add_row("Install interpreter", plan.interpreter)
            self.console.print(table)

            if check and check.installed:
                self.console.print("[dim]Installed:[/dim] " + ", ".join(_dependency_names(check.installed)))
            if check and check.missing:
                self.console.print("[yellow]Missing:[/yellow] " + ", ".join(_dependency_names(check.missing)))
            if plan and plan.rejected:
                for dependency, reason in plan.rejected.items():
                    self.console.print(f"[red]Rejected[/red] {dependency}: {reason}")
            if plan and plan.commands:
                self.console.print("[bold]Install plan:[/bold]")
                for command in plan.commands:
                    self.console.print("  " + " ".join(command))
            if plan and plan.reason:
                style = "yellow" if plan.allowed else "red"
                self.console.print(f"[{style}]{plan.reason}[/{style}]")
            if adapter_result.install_result:
                install_result = adapter_result.install_result
                if install_result.installed:
                    self.console.print("[green]Installed:[/green] " + ", ".join(install_result.installed))
                if install_result.failed:
                    self.console.print("[red]Failed:[/red] " + ", ".join(install_result.failed))
                if install_result.message:
                    self.console.print(install_result.message)

            if scan:
                for issue in scan.issues:
                    self.console.print(f"[yellow]{issue.kind}[/yellow] {issue.path}: {issue.message}")

    def _render_plain_analysis(self, analysis: ProjectAnalysisResult) -> None:
        print(f"Project root: {analysis.project_root}")
        print(f"Detected adapters: {', '.join(analysis.adapters) or 'none'}")
        print(f"Active project venv: {analysis.active_venv or 'none'}")
        print(f"Current interpreter: {analysis.interpreter}")

        for adapter_result in analysis.adapter_results:
            print(f"\n{adapter_result.adapter} analysis")
            scan = adapter_result.scan
            check = adapter_result.check
            plan = adapter_result.install_plan
            if scan:
                print(f"Scanned files: {scan.scanned_files}")
                print(f"Skipped files: {scan.skipped_files}")
                print(f"Parse errors: {scan.parse_error_count}")
            if check:
                print(f"Installed dependencies: {len(check.installed)}")
                print(f"Missing dependencies: {', '.join(_dependency_names(check.missing)) or 'none'}")
            if plan:
                print(f"Rejected unsafe dependencies: {len(plan.rejected)}")
                print(f"Install allowed: {'yes' if plan.allowed else 'no'}")
                print(f"Target venv: {plan.target or 'unknown'}")
                print(f"Install interpreter: {plan.interpreter}")
                if plan.commands:
                    print("Install plan:")
                    for command in plan.commands:
                        print("  " + " ".join(command))
                for dependency, reason in plan.rejected.items():
                    print(f"Rejected {dependency}: {reason}")
                if plan.reason:
                    print(plan.reason)
            if adapter_result.install_result:
                install_result = adapter_result.install_result
                print(f"Installed: {', '.join(install_result.installed) or 'none'}")
                print(f"Failed: {', '.join(install_result.failed) or 'none'}")
                if install_result.message:
                    print(install_result.message)
            if scan:
                for issue in scan.issues:
                    print(f"{issue.kind} {issue.path}: {issue.message}")
