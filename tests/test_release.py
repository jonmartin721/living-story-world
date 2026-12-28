"""The scripts that prepare a release."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from living_storyworld.webapp import app

SCRIPTS = Path(__file__).parent.parent / "scripts"


@pytest.fixture
def release_notes(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from release_notes import release_notes

    return release_notes


CHANGELOG = """# Changelog

## [Unreleased]

## [3.2.0] - 2026-12-28

### Fixed
- The gate opens

## [3.1.0] - 2026-12-27

### Added
"""


def test_the_notes_are_the_part_about_one_version(release_notes):
    assert release_notes(CHANGELOG, "3.2.0") == "### Fixed\n- The gate opens"


@pytest.mark.parametrize(
    "changelog, version",
    [
        (CHANGELOG, "3.1.0"),
        (CHANGELOG, "3.3.0"),
        (CHANGELOG, "3.2"),
        (CHANGELOG.replace(" - 2026-12-28", ""), "3.2.0"),
        (CHANGELOG.replace("## [3.2.0]", "### [3.2.0]"), "3.2.0"),
    ],
)
def test_a_version_without_notes_is_not_released(release_notes, changelog, version):
    with pytest.raises(SystemExit, match="CHANGELOG.md needs a section"):
        release_notes(changelog, version)


def test_the_download_lists_the_licenses_of_its_packages(monkeypatch, tmp_path):
    listed = subprocess.run(
        [sys.executable, str(SCRIPTS / "python_licenses.py")], capture_output=True, check=True, encoding="utf-8"
    ).stdout
    for name in ("Living Storyworld", "Python 3", "uvicorn ", "starlette ", "pillow ", "pyinstaller "):
        assert f"\n{name}" in listed
    assert "Encode OSS" in listed  # The license of uvicorn itself

    (tmp_path / "web").mkdir()
    (tmp_path / "licenses.txt").write_text("uvicorn", encoding="utf-8")
    (tmp_path / "web" / "licenses.md").write_text("react", encoding="utf-8")
    monkeypatch.setattr("living_storyworld.webapp.get_base_path", lambda: tmp_path)
    assert TestClient(app).get("/licenses.txt").text == "uvicorn\n\nreact"
