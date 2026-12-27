"""Writes out what CHANGELOG.md says about one version, or fails if there is nothing.

python scripts/release_notes.py 3.2.0
"""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).parent.parent / "CHANGELOG.md"


def release_notes(changelog: str, version: str) -> str:
    heading = rf"^## \[{re.escape(version)}\] - \d{{4}}-\d\d-\d\d[ \t]*\n"
    found = re.search(rf"{heading}(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL)
    notes = found[1].strip() if found else ""
    if not re.search(r"^- \S", notes, re.MULTILINE):
        raise SystemExit(f"CHANGELOG.md needs a section with this heading, and changes below it: ## [{version}] - YYYY-MM-DD")
    return notes


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(release_notes(CHANGELOG.read_text(encoding="utf-8"), sys.argv[1]))
