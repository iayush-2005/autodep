"""Output for CI systems: GitHub annotations and SARIF 2.1.0."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from autodep import __version__
from autodep.core.models import Finding, ProjectAnalysisResult
from autodep.findings import RULES

_PROJECT_URL = "https://github.com/iayush-2005/autodep"


def _findings(analysis: ProjectAnalysisResult) -> list[Finding]:
    return [item for result in analysis.adapter_results for item in result.findings]


def _repository_path(analysis: ProjectAnalysisResult, item: Finding) -> str:
    """Path as the repository sees it, also when autodep looks at a subfolder."""
    file = item.file.split("#")[0]
    if not file:
        return ""
    path = Path(analysis.project_root) / file
    try:
        return path.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return file


def _message(item: Finding) -> str:
    message = item.message if item.message.endswith("?") else f"{item.message}."
    return f"{message} Tip: {item.hint}." if item.hint else message


def _escape(text: str, is_property: bool = False) -> str:
    """GitHub reads these characters as commands, and file names can contain them."""
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if is_property else text


def render_github(analysis: ProjectAnalysisResult) -> str:
    lines = []
    for item in _findings(analysis):
        properties = {"title": f"{item.code} {RULES[item.code][0]}"}
        path = _repository_path(analysis, item)
        if path:
            properties = {"file": path, "line": str(max(1, item.line)), **properties}
        text = ",".join(f"{key}={_escape(value, True)}" for key, value in properties.items())
        lines.append(f"::{item.severity} {text}::{_escape(_message(item))}\n")
    return "".join(lines)


def render_sarif(analysis: ProjectAnalysisResult) -> str:
    codes = list(RULES)
    results: list[dict[str, Any]] = []
    for item in _findings(analysis):
        # GitHub only shows results that point at a file.
        path = _repository_path(analysis, item) or "pyproject.toml"
        results.append(
            {
                "ruleId": item.code,
                "ruleIndex": codes.index(item.code),
                "level": item.severity,
                "message": {"text": _message(item)},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": quote(path)},
                            "region": {"startLine": max(1, item.line)},
                        }
                    }
                ],
                "partialFingerprints": {"autodep/v1": f"{item.code}:{item.package}:{path}"},
            }
        )
    rules = [
        {
            "id": code,
            "name": name.capitalize(),
            "shortDescription": {"text": text},
            "fullDescription": {"text": text},
            "help": {"text": f"See {_PROJECT_URL}#rules"},
            "helpUri": f"{_PROJECT_URL}#rules",
        }
        for code, (name, text) in RULES.items()
    ]
    document = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "autodep",
                        "version": __version__,
                        "informationUri": _PROJECT_URL,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(document, indent=2)
