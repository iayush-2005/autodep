import logging
from rich.logging import RichHandler

def get_logger(name: str) -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(markup=True, show_path=False)]
    )
    return logging.getLogger(f"autodep.{name}")
