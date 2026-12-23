"""What we know about popular packages without asking the network."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

from autodep.names import as_module, canonical, edit_distance_at_most_one

# Hand-checked choices. They win over the generated list, because several packages can
# provide the same import and only one of them is what people usually mean.
PACKAGE_MAPPINGS = {
    "Crypto": "pycryptodome",
    "MySQLdb": "mysqlclient",
    "PIL": "Pillow",
    "PySide6": "PySide6",
    "airflow": "apache-airflow",
    "attr": "attrs",
    "bs4": "beautifulsoup4",
    "cupy": "cupy",
    "cv2": "opencv-python",
    "dateutil": "python-dateutil",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "PyMuPDF",
    "git": "GitPython",
    "google.protobuf": "protobuf",
    "jose": "python-jose",
    "jwt": "PyJWT",
    "magic": "python-magic",
    "multipart": "python-multipart",
    "mpl_toolkits": "matplotlib",
    "pkg_resources": "setuptools",
    "pptx": "python-pptx",
    "psycopg2": "psycopg2-binary",
    "pylab": "matplotlib",
    "pythoncom": "pywin32",
    "sagemaker": "sagemaker",
    "serial": "pyserial",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "slugify": "python-slugify",
    "telegram": "python-telegram-bot",
    "usb": "pyusb",
    "win32api": "pywin32",
    "win32com": "pywin32",
    "win32con": "pywin32",
    "win32gui": "pywin32",
    "yaml": "PyYAML",
    "zmq": "pyzmq",
}

# Many packages share these names, and a few old ones wrongly claim the whole name.
_SHARED = frozenset({"azure", "backports", "google", "keyrings", "nvidia"})
# Shipped by accident inside some wheels. Nobody installs those packages for them.
_ACCIDENTAL = frozenset({"bench", "build_backend", "third_party", "vendor"})

# A lookalike of one of these is worth stopping for. Further down the list, short names
# are close to each other by chance.
_TYPO_TARGETS = 1500


@lru_cache(maxsize=1)
def _known() -> dict[str, list[str] | None]:
    """Package -> import names, most popular first. None means 'popular, contents unknown'."""
    text = resources.files("autodep").joinpath("data/packages.txt").read_text("utf-8")
    known: dict[str, list[str] | None] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        name, equals, modules = line.partition("=")
        if name.endswith("?"):
            known[name[:-1]] = None
        elif equals:
            known[name] = [module for module in modules.split(",") if module]
        else:
            known[name] = [as_module(name)]
    return known


@lru_cache(maxsize=1)
def _by_import() -> dict[str, str]:
    result: dict[str, str] = {}
    for name, modules in _known().items():
        for module in modules or []:
            # `import click` means the package click, even if something more popular
            # happens to ship a copy of it.
            if module in _SHARED | _ACCIDENTAL:
                continue
            if module not in result or as_module(name) == module:
                result[module] = name
    return result | PACKAGE_MAPPINGS


@lru_cache(maxsize=1)
def _namespaces() -> frozenset[str]:
    """Import names shared by many packages, such as google or azure."""
    dotted = [name for name in _by_import() if "." in name]
    owned = {name for name in _by_import() if "." not in name}
    return frozenset(name.split(".")[0] for name in dotted) - owned


def package_for_import(module: str) -> str | None:
    return _by_import().get(module)


def is_namespace(module: str) -> bool:
    return module in _namespaces()


def is_popular(name: str) -> bool:
    return canonical(name) in _known()


def known_modules(name: str) -> list[str] | None:
    """Import names of a popular package, or None when we do not know them."""
    curated = [
        module
        for module, package in PACKAGE_MAPPINGS.items()
        if canonical(package) == canonical(name)
    ]
    generated = _known().get(canonical(name))
    if generated is None and not curated:
        return None
    return sorted({*curated, *(generated or [])})


def lookalike_of(name: str) -> str | None:
    """The popular package this name is one typo away from, if any."""
    wanted = canonical(name)
    if len(wanted) < 4 or is_popular(wanted):
        return None
    # AI tools like to invent names such as python-requests or requests-python.
    bare = wanted.removeprefix("python-").removesuffix("-python")
    if bare != wanted and is_popular(bare):
        return bare
    squashed = wanted.replace("-", "")
    for index, popular in enumerate(_known()):
        if index >= _TYPO_TARGETS:
            break
        if len(popular) >= 4 and (
            edit_distance_at_most_one(wanted, popular) or squashed == popular.replace("-", "")
        ):
            return popular
    return None
