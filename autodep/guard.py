"""Safety checks on a package *before* it is installed or written to a file.

Anyone can upload any unused name to PyPI, and AI tools sometimes invent package names that
attackers then register ("slopsquatting"). So "the name exists" is not good enough.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from autodep import packages
from autodep.core.config import Config
from autodep.core.models import DependencyCandidate
from autodep.import_utils import GUESS
from autodep.names import canonical, prefixes
from autodep.pypi import NetworkError, PyPIClient, Vulnerability

SUSPICIOUS, VULNERABLE, UNCHECKED = "suspicious", "vulnerable", "unchecked"
PRIVATE = "private"
_BAD_STATUS = {"quarantined": "PyPI has quarantined it as possible malware"}


@dataclass
class Verdict:
    """``kind`` is empty when the package may be used."""

    name: str
    kind: str = ""
    reason: str = ""
    latest: str = ""
    vulnerabilities: list[Vulnerability] = field(default_factory=list)
    # A problem worth knowing about that the user cannot avoid by picking another version.
    warning: str = ""

    @property
    def blocked(self) -> bool:
        return bool(self.kind)


def pinned_version(requirement: str | None) -> str:
    """'flask==3.0.0' -> '3.0.0'. Empty when the version is not exact."""
    match = re.search(r"\]?==([^,=*]+)$", requirement or "")
    return match[1] if match and "," not in (requirement or "") else ""


def describe_vulnerabilities(items: list[Vulnerability]) -> str:
    shown = ", ".join(item.id for item in items[:3])
    more = f" and {len(items) - 3} more" if len(items) > 3 else ""
    fixed = sorted({version for item in items for version in item.fixed_in}, key=_version_key)
    advice = f"; fixed in {fixed[-1]}" if fixed else "; no fixed version yet"
    count = (
        "a known security problem" if len(items) == 1 else f"{len(items)} known security problems"
    )
    return f"{count} ({shown}{more}{advice})"


def _version_key(version: str) -> list[int]:
    return [int(part) for part in re.findall(r"\d+", version)]


def vet(candidate: DependencyCandidate, client: PyPIClient, config: Config) -> Verdict:
    """Decide whether one package may be installed."""
    name = candidate.name
    verdict = Verdict(name=name)
    try:
        project = client.project(name)
        verdict.latest = project.latest
        verdict.kind, verdict.reason = _judge(candidate, client, config)
        if not verdict.kind:
            pin = pinned_version(candidate.requirement)
            # With a range such as '<3' the version is unknown until the installer decides.
            if pin:
                verdict.vulnerabilities = client.vulnerabilities(name, pin)
            elif not re.search(r"<|~=|==", candidate.requirement or ""):
                verdict.vulnerabilities = project.vulnerabilities
            if verdict.vulnerabilities:
                version = pin or f"{project.latest}, the newest version,"
                problems = describe_vulnerabilities(verdict.vulnerabilities)
                text = f"version {version} has {problems}"
                # Stopping only helps when there is a better version to choose.
                if pin and any(item.fixed_in for item in verdict.vulnerabilities):
                    verdict.kind, verdict.reason = VULNERABLE, text
                else:
                    verdict.warning = text
    except NetworkError as exc:
        # Popular names are not made up, so being offline is no reason to distrust them.
        if not packages.is_popular(name):
            verdict.kind, verdict.reason = UNCHECKED, f"could not be checked on PyPI ({exc})"
    if canonical(name) in {canonical(item) for item in config.allow}:
        verdict.kind = verdict.reason = verdict.warning = ""
    return verdict


def _judge(candidate: DependencyCandidate, client: PyPIClient, config: Config) -> tuple[str, str]:
    name = candidate.name
    lookalike = packages.lookalike_of(name)
    did_you_mean = f"; did you mean {lookalike}?" if lookalike else ""
    project = client.project(name)
    if not project.exists:
        return SUSPICIOUS, f"there is no package with this name on PyPI{did_you_mean}"
    if project.status in _BAD_STATUS:
        return SUSPICIOUS, _BAD_STATUS[project.status]
    age = project.age_days()
    if age is None:
        return SUSPICIOUS, f"the name exists on PyPI but has no files{did_you_mean}"
    if age < config.min_package_age_days:
        return SUSPICIOUS, (
            f"it first appeared on PyPI only {age} days ago "
            f"(the limit is {config.min_package_age_days}){did_you_mean}"
        )
    # An old project with a similar name is normally genuine if the user typed it into a
    # dependency file, but not if it was only guessed from an import.
    guessed = candidate.reason == GUESS
    if lookalike and (guessed or age < 365):
        return SUSPICIOUS, f"the name is one typo away from {lookalike}, which is far more popular"
    if guessed:
        return _check_contents(candidate, client)
    return "", ""


def _check_contents(candidate: DependencyCandidate, client: PyPIClient) -> tuple[str, str]:
    """The package was guessed from the import name, so look inside before trusting it."""
    modules = client.provided_modules(candidate.name)
    imports: Iterable[str] = candidate.metadata.get("imports", [candidate.import_name])
    if modules is None:
        return SUSPICIOUS, (
            "autodep only guessed this name from the import, and the package has no wheel to "
            "confirm it with"
        )
    if any(name in modules for module in imports for name in prefixes(module)):
        return "", ""
    provides = ", ".join(modules[:3]) or "no importable module"
    return SUSPICIOUS, f"this PyPI package provides {provides}, not {next(iter(imports))}"


def vet_all(
    candidates: Iterable[DependencyCandidate], client: PyPIClient, config: Config
) -> dict[str, Verdict]:
    wanted: dict[str, DependencyCandidate] = {}
    verdicts: dict[str, Verdict] = {}
    for item in candidates:
        key = canonical(item.name)
        if config.is_private(item.name):
            reason = "it is marked private, so install it from your own package index"
            verdicts[key] = Verdict(item.name, PRIVATE, reason)
        else:
            wanted.setdefault(key, item)
    if len(wanted) > 1:
        client.prefetch(item.name for item in wanted.values())
    return verdicts | {key: vet(item, client, config) for key, item in wanted.items()}
