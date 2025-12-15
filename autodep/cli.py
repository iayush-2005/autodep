"""
Command-line interface for autodep.
Implements the Adapter Pattern to support multiple languages.
"""

import sys
import argparse
from pathlib import Path
from typing import List, Optional

# Third-party UI
try:
    from rich.console import Console
    from rich.panel import Panel
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False
    print("Warning: 'rich' library not found. UI will be basic.")

# Internal Imports
from autodep.core.config import Config
from autodep.core.base_adapter import BaseAdapter
from autodep.adapters.python_adapter import PythonAdapter
from autodep.logger import get_logger
from autodep.installer import in_virtualenv

logger = get_logger("cli")
console = Console() if RICH_AVAILABLE else None

def get_adapters() -> List[BaseAdapter]:
    """
    Registry of available language adapters.
    Add new languages (Node, Rust, Go) here in the future.
    """
    return [
        PythonAdapter(),
    ]

def prompt_for_project_path() -> Path:
    """Interactively prompt user for path."""
    if RICH_AVAILABLE:
        console.print(Panel("📁 Enter your project path", expand=False))
        user_input = input("> ").strip()
    else:
        print("\n📁 Enter your project path:")
        user_input = input("> ").strip()

    return Path(user_input).resolve() if user_input else Path.cwd()

def main():
    """Main CLI Entry Point."""

    # 1. Argument Parsing
    parser = argparse.ArgumentParser(description="Autodep: Multi-language dependency manager")
    parser.add_argument("path", nargs="?", default=".", help="Project directory to scan")
    parser.add_argument("-f", "--force", action="store_true", help="Bypass safety checks (e.g. venv)")
    args = parser.parse_args()

    # Handle interactive mode vs argument mode
    if len(sys.argv) == 1 and sys.stdin.isatty():
        project_path = prompt_for_project_path()
    else:
        project_path = Path(args.path).resolve()

    if not project_path.is_dir():
        msg = f"❌ Path does not exist: {project_path}"
        if RICH_AVAILABLE:
            console.print(f"[bold red]{msg}[/bold red]")
        else:
            print(msg)
        sys.exit(1)

    # 2. Configuration & Detection
    config = Config()
    adapters = get_adapters()
    active_adapter: Optional[BaseAdapter] = None

    logger.info(f"Scanning {project_path} for supported languages...")

    for adapter in adapters:
        if adapter.detect(project_path):
            active_adapter = adapter
            break

    if not active_adapter:
        msg = "❌ No supported language detected in this directory."
        if RICH_AVAILABLE:
            console.print(f"[bold red]{msg}[/bold red]")
            console.print("Supported: Python")
        else:
            print(msg)
        sys.exit(1)

    if RICH_AVAILABLE:
        console.print(f"[bold green]✅ Detected Project Type: {active_adapter.name}[/bold green]")
    logger.info(f"Active adapter: {active_adapter.name}")

    # 3. Scanning Phase
    if RICH_AVAILABLE:
        with console.status(f"[cyan]Scanning for {active_adapter.name} dependencies...[/cyan]"):
            deps = active_adapter.scan(project_path, config.get_ignore_patterns())
    else:
        print(f"Scanning for {active_adapter.name} dependencies...")
        deps = active_adapter.scan(project_path, config.get_ignore_patterns())

    if not deps:
        if RICH_AVAILABLE:
            console.print("[yellow]No dependencies found in source code.[/yellow]")
        else:
            print("No dependencies found.")
        sys.exit(0)

    # 4. Checking Phase
    installed, missing = active_adapter.check(deps)

    if installed:
        logger.info(f"Found {len(installed)} installed dependencies.")
        if RICH_AVAILABLE:
            console.print(f"[dim]✔ {len(installed)} dependencies already installed[/dim]")

    if not missing:
        if RICH_AVAILABLE:
            console.print("[bold green]🎉 All dependencies are satisfied![/bold green]")
        else:
            print("🎉 All dependencies are satisfied!")
        sys.exit(0)

    # 5. Reporting Phase
    if RICH_AVAILABLE:
        console.print(Panel(f"[bold red]Found {len(missing)} missing dependencies[/bold red]", expand=False))
        for dep in missing:
            console.print(f"  ❌ {dep}")
    else:
        print(f"🚨 Found {len(missing)} missing dependencies:")
        for dep in missing:
            print(f"  ❌ {dep}")

    # 6. Safety Check (Python Specific Logic)
    if active_adapter.name == "Python" and not args.force:
        if not in_virtualenv():
            warning = "⚠️  Warning: You are not in a virtual environment."
            if RICH_AVAILABLE:
                console.print(f"\n[bold yellow]{warning}[/bold yellow]")
            else:
                print(f"\n{warning}")

            if input("Continue anyway? (y/N) ").lower() != 'y':
                sys.exit(1)

    # 7. Installation Phase
    confirm_msg = f"\nInstall {len(missing)} packages? (Y/n) "
    if input(confirm_msg).lower() in ('', 'y'):
        success = active_adapter.install(missing, project_path)

        if success:
            if RICH_AVAILABLE:
                console.print("[bold green]🚀 Installation Complete![/bold green]")
            else:
                print("🚀 Installation Complete!")

            # Post-install hooks
            if active_adapter.name == "Python":
                from autodep.installer import export_requirements
                export_requirements(project_path)
        else:
            if RICH_AVAILABLE:
                console.print("[bold red]❌ Installation failed.[/bold red]")
            else:
                print("❌ Installation failed.")
            sys.exit(1)

if __name__ == "__main__":
    main()