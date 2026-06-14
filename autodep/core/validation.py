"""Dependency spec validation for safe installers."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Tuple


SAFE_DISTRIBUTION_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
UNSAFE_MARKERS = (
    "://",
    "git+",
    "hg+",
    "svn+",
    "bzr+",
    "@",
    ";",
    "&",
    "|",
    "`",
    "$",
    "\\",
    "\n",
    "\r",
)


def validate_dependency_spec(spec: str) -> Tuple[bool, str]:
    """Allow only plain distribution names by default."""
    value = (spec or "").strip()
    if not value:
        return False, "empty dependency spec"
    if value != spec:
        return False, "dependency spec must not contain leading or trailing whitespace"
    if value.startswith("-"):
        return False, "pip flags and editable installs are not allowed"
    if "/" in value:
        return False, "local paths and URL paths are not allowed"
    if any(marker in value for marker in UNSAFE_MARKERS):
        return False, "URLs, VCS specs, environment markers, and shell metacharacters are not allowed"
    if any(operator in value for operator in ("<", ">", "=", "~", "!", "[")):
        return False, "version specifiers and extras are not allowed by the default safety policy"
    if not SAFE_DISTRIBUTION_RE.match(value):
        return False, "dependency must be a plain package/distribution name"
    return True, ""


def split_valid_dependencies(dependencies: Iterable[str]) -> Tuple[List[str], Dict[str, str]]:
    accepted: List[str] = []
    rejected: Dict[str, str] = {}
    seen = set()

    for dependency in dependencies:
        valid, reason = validate_dependency_spec(dependency)
        if not valid:
            rejected[dependency] = reason
            continue
        if dependency not in seen:
            accepted.append(dependency)
            seen.add(dependency)

    return accepted, rejected
