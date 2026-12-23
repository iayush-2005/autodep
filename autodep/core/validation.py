"""Checks on every string that will be handed to an installer."""

from __future__ import annotations

import re
from collections.abc import Iterable

from autodep.names import is_valid_name

_VERSION = r"(?:===|==|~=|!=|<=|>=|<|>)\s*[A-Za-z0-9][A-Za-z0-9.*+!_-]*"
_REQUIREMENT_RE = re.compile(
    r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)"
    r"(?P<extras>\[[A-Za-z0-9._-]+(?:\s*,\s*[A-Za-z0-9._-]+)*\])?"
    rf"\s*(?P<versions>{_VERSION}(?:\s*,\s*{_VERSION})*)?"
)


def validate_dependency_spec(spec: str, allow_versions: bool = False) -> tuple[bool, str]:
    """Accept a plain package name, plus extras and versions when they were declared.

    This is an allowlist: flags, URLs, paths, VCS links, environment markers and shell
    characters can never match, so there is no list of bad strings to keep up to date.
    """
    if not spec or not spec.strip():
        return False, "empty dependency spec"
    if spec != spec.strip():
        return False, "spaces around the name are not allowed"
    if is_valid_name(spec):
        return True, ""
    if allow_versions and _REQUIREMENT_RE.fullmatch(spec):
        return True, ""
    return False, "not a plain package name"


def split_valid_dependencies(
    dependencies: Iterable[str], allow_versions: bool = False
) -> tuple[list[str], dict[str, str]]:
    accepted: list[str] = []
    rejected: dict[str, str] = {}
    for spec in dependencies:
        valid, reason = validate_dependency_spec(spec, allow_versions)
        if not valid:
            rejected[spec] = reason
        elif spec not in accepted:
            accepted.append(spec)
    return accepted, rejected
