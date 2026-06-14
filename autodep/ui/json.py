from __future__ import annotations

import json
from typing import Any


def render_json(data: Any) -> str:
    if hasattr(data, "to_dict"):
        data = data.to_dict()
    return json.dumps(data, indent=2, sort_keys=True)
