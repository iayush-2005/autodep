"""Fail when an installed package does not have a permissive licence.

It looks at every package in the current environment, so indirect dependencies count too.
Reads metadata only.
"""

from __future__ import annotations

import re
import sys
from importlib import metadata

ALLOWED = re.compile(
    r"\b(MIT|MIT-0|MIT-CMU|BSD|0BSD|BSD-[23]-Clause|Apache|Apache-2\.0|ISC|PSF|PSF-2\.0|"
    r"Python Software Foundation|Zlib|Unlicense|CC0-1\.0|HPND)\b",
    re.IGNORECASE,
)
# MPL-2.0 is not in the list on purpose, although it only affects changes to the package
# itself. Name such a tool here, with a reason, if it is ever needed for development.
EXCEPTIONS: dict[str, str] = {
    "pathspec": "MPL-2.0; used by mypy, development only, never shipped with autodep",
}
FORBIDDEN = re.compile(r"\b(A|L)?GPL|\bGNU\b|\bSSPL|\bBUSL|\bNonCommercial\b", re.IGNORECASE)


def licence_of(distribution: metadata.Distribution) -> str:
    fields = distribution.metadata
    if "License-Expression" in fields:
        return str(fields["License-Expression"])
    classifiers = [
        item.rsplit("::", 1)[-1].strip()
        for item in fields.get_all("Classifier") or []
        if item.startswith("License ::") and not item.endswith("OSI Approved")
    ]
    text = str(fields["License"]).strip() if "License" in fields else ""
    return "; ".join(classifiers) or (text.splitlines()[0] if text else "")


def is_allowed(licence: str) -> bool:
    """Every part of 'A AND B' must be fine; for 'A OR B' one good part is enough."""
    required = re.split(r"\s+AND\s+|;", licence.replace("(", " ").replace(")", " "))
    return bool(licence) and all(
        any(
            ALLOWED.search(part) and not FORBIDDEN.search(part)
            for part in re.split(r"\s+OR\s+", item)
        )
        for item in required
    )


def main() -> int:
    problems = 0
    rows = sorted(
        {
            (item.metadata["Name"], item.version, licence_of(item))
            for item in metadata.distributions()
        },
        key=lambda row: row[0].lower(),
    )
    for name, version, licence in rows:
        if is_allowed(licence):
            mark = "ok     "
        elif name in EXCEPTIONS:
            mark, licence = "allowed", EXCEPTIONS[name]
        else:
            mark, problems = "PROBLEM", problems + 1
        print(f"{mark}  {name} {version}: {licence or 'no licence found'}")
    print(f"\n{len(rows)} packages, {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
