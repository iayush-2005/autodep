"""Make a .venv next to this repository, install autodep into it, and start it.

Uses only the standard library, so it works before anything is installed. start.sh and
start.bat call it. Extra arguments go to autodep.
"""

from __future__ import annotations

import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINIMUM = (3, 11)


def venv_python(folder: Path) -> Path:
    if sys.platform == "win32":
        return folder / "Scripts" / "python.exe"
    return folder / "bin" / "python"


def main() -> int:
    if sys.version_info < MINIMUM:
        print(f"autodep needs Python {MINIMUM[0]}.{MINIMUM[1]} or newer.", file=sys.stderr)
        return 2
    folder = ROOT / ".venv"
    python = str(venv_python(folder))
    if not Path(python).exists():
        print(f"Creating {folder}", file=sys.stderr)
        venv.create(folder, with_pip=True)
    ready = subprocess.run(
        [python, "-I", "-c", "import autodep, rich, tomlkit, prompt_toolkit"],
        capture_output=True,
        check=False,
    )
    if ready.returncode != 0:
        print("Installing autodep into it", file=sys.stderr)
        subprocess.run([python, "-m", "ensurepip"], capture_output=True, check=False)
        command = [python, "-I", "-m", "pip", "install", "--quiet", "-e", str(ROOT)]
        subprocess.run(command, check=True)
    return subprocess.run([python, "-I", "-m", "autodep", *sys.argv[1:]], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
