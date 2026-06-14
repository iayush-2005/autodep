import platform
import subprocess
import sys
from pathlib import Path

from autodep.logger import get_logger

logger = get_logger("venv_setup")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def create_venv_at(project_root: Path) -> Path:
    root = project_root.resolve()
    venv_path = root / ".venv"
    if not venv_path.exists():
        logger.info("Creating virtual environment at: %s", venv_path)
        subprocess.check_call([sys.executable, "-m", "venv", str(venv_path)])
    return venv_path


def get_venv_python(venv_path: Path) -> str:
    scripts_dir = "Scripts" if platform.system() == "Windows" else "bin"
    exe = "python.exe" if platform.system() == "Windows" else "python"
    return str(venv_path.resolve() / scripts_dir / exe)


def main() -> None:
    root = repo_root()
    logger.info("Using repository root: %s", root)

    venv_path = create_venv_at(root)
    venv_python = get_venv_python(venv_path)

    logger.info("Launching autodep CLI with: %s", venv_python)
    subprocess.run([venv_python, "-m", "autodep.cli"], cwd=str(root), check=True)


if __name__ == "__main__":
    main()
