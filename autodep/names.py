"""Small helpers for package and module names."""

from __future__ import annotations

import re

_NAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def canonical(name: str) -> str:
    """PyPI treats Foo_Bar, foo.bar and foo-bar as the same project."""
    return re.sub(r"[-_.]+", "-", name).lower()


def as_module(name: str) -> str:
    """The import name a package would have if it simply matched its own name."""
    return canonical(name).replace("-", "_")


def is_valid_name(name: str) -> bool:
    return len(name) <= 200 and _NAME_RE.fullmatch(name) is not None


def prefixes(module: str) -> list[str]:
    """'a.b.c' -> ['a.b.c', 'a.b', 'a'] (longest first)."""
    parts = module.split(".")
    return [".".join(parts[:end]) for end in range(len(parts), 0, -1)]


def edit_distance_at_most_one(left: str, right: str) -> bool:
    """True when one typo (add, drop, change or swap a letter) separates two names."""
    if left == right:
        return True
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) > 1:
        return False
    start = 0
    while start < len(left) and left[start] == right[start]:
        start += 1
    if len(left) < len(right):
        return left[start:] == right[start + 1 :]
    if left[start + 1 :] == right[start + 1 :]:
        return True
    return (
        left[start : start + 2] == right[start : start + 2][::-1]
        and left[start + 2 :] == right[start + 2 :]
    )
