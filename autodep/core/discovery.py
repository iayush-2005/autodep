from __future__ import annotations

from autodep.adapters.python_adapter import PythonAdapter
from autodep.core.base_adapter import BaseAdapter


def builtin_adapters() -> list[BaseAdapter]:
    return [PythonAdapter()]
