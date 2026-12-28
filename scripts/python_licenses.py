"""Collects the licenses of everything in the desktop app that isn't part of its interface."""

import re
import sys
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).parent.parent
LICENSE_FILE = re.compile(r"(^|/)(licen[cs]es?|copying|notice)[^/]*(/[^/]+)*$", re.IGNORECASE)


def packages() -> list[Distribution]:
    """What requirements.txt installs here, with what those need. PyInstaller puts its own starter in the app."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    waiting = [(Requirement(line), "") for line in [*lines, "pyinstaller"] if line.strip()]
    found: dict[str, Distribution] = {}
    seen = set()
    while waiting:
        needed, extra = waiting.pop()
        if (str(needed), extra) in seen or (needed.marker and not needed.marker.evaluate({"extra": extra})):
            continue
        seen.add((str(needed), extra))
        try:
            package = distribution(needed.name)
        except PackageNotFoundError:
            continue
        found[package.metadata["Name"].lower()] = package
        for line in package.requires or []:
            waiting += [(Requirement(line), extra) for extra in ("", *needed.extras)]
    return [found[name] for name in sorted(found)]


def licenses_of(package: Distribution) -> str:
    texts = []
    for file in package.files or []:
        if ".dist-info/" in str(file).replace("\\", "/") and LICENSE_FILE.search(str(file).replace("\\", "/")):
            texts.append(Path(str(file.locate())).read_text(encoding="utf-8", errors="replace").strip())
    named = package.metadata.get("License-Expression") or package.metadata.get("License") or ", ".join(
        kind.rpartition(" :: ")[2] for kind in package.metadata.get_all("Classifier", []) if kind.startswith("License")
    )
    return "\n\n".join(dict.fromkeys(texts)) or named or "It does not say. See its page on https://pypi.org"


def python_license() -> str:
    for folder in (Path(sys.base_prefix), Path(sys.base_prefix) / "lib" / f"python3.{sys.version_info.minor}"):
        if (folder / "LICENSE.txt").exists():
            return (folder / "LICENSE.txt").read_text(encoding="utf-8", errors="replace").strip()
    return "Python Software Foundation License: https://docs.python.org/3/license.html"


def collect() -> str:
    sections = [
        ("Living Storyworld", (ROOT / "LICENSE").read_text(encoding="utf-8").strip()),
        (f"Python {sys.version.split()[0]}", python_license()),
        *((f"{package.metadata['Name']} {package.version}", licenses_of(package)) for package in packages()),
    ]
    line = "-" * 79
    return "\n\n".join(f"{line}\n{name}\n{line}\n\n{text}" for name, text in sections) + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(collect())
