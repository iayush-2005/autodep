from __future__ import annotations

import pytest

from autodep import packages
from autodep.names import canonical, edit_distance_at_most_one, is_valid_name, prefixes
from autodep.wheel import modules_from_paths


def test_names() -> None:
    assert canonical("Foo__Bar.baz") == "foo-bar-baz"
    assert prefixes("a.b.c") == ["a.b.c", "a.b", "a"]
    assert is_valid_name("zope.interface")
    for bad in ["", "-r", "a b", "a\n", "a/b", "../x", "é", "a;b", "a" * 201]:
        assert not is_valid_name(bad), bad


@pytest.mark.parametrize(
    ("left", "right", "close"),
    [
        ("requests", "reqeusts", True),
        ("requests", "request", True),
        ("requests", "requestss", True),
        ("requests", "raquests", True),
        ("requests", "requests", True),
        ("requests", "rqeuests2", False),
        ("numpy", "scipy", False),
        ("abcd", "abdc", True),
        ("abcd", "badc", False),
    ],
)
def test_one_typo(left: str, right: str, close: bool) -> None:
    assert edit_distance_at_most_one(left, right) is close
    assert edit_distance_at_most_one(right, left) is close


def test_wheel_contents() -> None:
    names = [
        "yaml/__init__.py",
        "yaml/loader.py",
        "_yaml/__init__.py",
        "six.py",
        "fast.cpython-313-x86_64-linux-gnu.so",
        "google/cloud/storage/__init__.py",
        "google/cloud/_private/__init__.py",
        "tests/__init__.py",
        "pkg-1.0.data/purelib/extra/__init__.py",
        "pkg-1.0.data/scripts/tool.py",
        "pkg-1.0.dist-info/METADATA",
        "data/readme.txt",
        "../evil.py",
        "not-a-module/__init__.py",
    ]
    assert modules_from_paths(names) == ["extra", "fast", "google.cloud.storage", "six", "yaml"]


def test_many_loose_modules_are_one_package() -> None:
    assert modules_from_paths(f"big/m{number}.py" for number in range(20)) == ["big"]


def test_package_knowledge() -> None:
    assert packages.package_for_import("yaml") == "PyYAML"
    assert packages.package_for_import("requests") == "requests"
    assert packages.package_for_import("google.cloud.storage") == "google-cloud-storage"
    assert packages.is_namespace("google")
    assert packages.is_namespace("azure")
    assert not packages.is_namespace("requests")
    assert packages.known_modules("pyyaml") == ["yaml"]
    assert packages.known_modules("no-such-package-here") is None
    for word in ("utils", "config", "helpers", "tests", "models", "main"):
        assert packages.package_for_import(word) is None, word


def test_lookalikes() -> None:
    assert packages.lookalike_of("reqeusts") == "requests"
    assert packages.lookalike_of("python-requests") == "requests"
    assert packages.lookalike_of("scikitlearn") == "scikit-learn"
    assert packages.lookalike_of("requests") is None
    assert packages.lookalike_of("abc") is None
    assert packages.lookalike_of("something-entirely-different") is None
