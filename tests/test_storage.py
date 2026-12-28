import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from living_storyworld.storage import (
    WorldBusyError,
    WorldLock,
    new_world,
    read_json,
    read_text,
    resolve_storage_root,
    slugify,
    validate_slug,
    write_json,
)


class TestSlugify:
    """Test slug generation from arbitrary strings."""

    def test_basic_conversion(self):
        assert slugify("My World") == "my-world"
        assert slugify("Test 123") == "test-123"
        assert slugify("Hello  World") == "hello-world"

    def test_single_character(self):
        assert slugify("a") == "a"
        assert slugify("A") == "a"
        assert slugify("5") == "5"

    def test_special_characters_stripped(self):
        assert slugify("hello@world!") == "helloworld"
        assert slugify("test_name") == "testname"
        assert slugify("my.world") == "myworld"

    def test_consecutive_hyphens_collapsed(self):
        assert slugify("hello---world") == "hello-world"
        assert slugify("test - - name") == "test-name"

    def test_leading_trailing_hyphens_removed(self):
        assert slugify("-hello-") == "hello"
        assert slugify("---test---") == "test"

    def test_empty_string_fallback(self):
        assert slugify("") == "world"
        assert slugify("   ") == "world"
        assert slugify("!!!") == "world"

    def test_path_traversal_sanitization(self):
        # slugify sanitizes dangerous input rather than rejecting it
        assert slugify("../parent") == "parent"
        assert slugify("foo/../bar") == "foobar"
        assert slugify("test/path") == "testpath"
        assert slugify("test\\path") == "testpath"

    def test_dot_prefix_sanitization(self):
        # slugify strips leading dots during sanitization
        assert slugify(".hidden") == "hidden"
        assert slugify("..secret") == "secret"

    def test_length_limits(self):
        valid = "a" * 100
        assert slugify(valid) == valid

        too_long = "a" * 101
        with pytest.raises(ValueError, match="too long"):
            slugify(too_long)


class TestValidateSlug:
    """Test validation of pre-existing slugs from API/URL."""

    def test_valid_slugs(self):
        assert validate_slug("my-world") == "my-world"
        assert validate_slug("test-123") == "test-123"
        assert validate_slug("a") == "a"
        assert validate_slug("world") == "world"

    def test_path_traversal_prevention(self):
        with pytest.raises(ValueError, match="path traversal"):
            validate_slug("../parent")
        with pytest.raises(ValueError, match="path traversal"):
            validate_slug("/absolute")
        with pytest.raises(ValueError, match="path traversal"):
            validate_slug("foo/../bar")
        with pytest.raises(ValueError, match="path traversal"):
            validate_slug("test\\path")

    def test_invalid_prefixes(self):
        with pytest.raises(ValueError, match="cannot start with dot or dash"):
            validate_slug(".hidden")
        with pytest.raises(ValueError, match="cannot start with dot or dash"):
            validate_slug("-test")

    def test_invalid_format(self):
        with pytest.raises(ValueError, match="lowercase letters, numbers, and hyphens"):
            validate_slug("Test")
        with pytest.raises(ValueError, match="lowercase letters, numbers, and hyphens"):
            validate_slug("my_world")
        with pytest.raises(ValueError, match="lowercase letters, numbers, and hyphens"):
            validate_slug("my world")
        with pytest.raises(ValueError, match="lowercase letters, numbers, and hyphens"):
            validate_slug("test!")

    def test_empty_slug(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            validate_slug("")

    def test_length_limits(self):
        valid = "a" * 100
        assert validate_slug(valid) == valid

        too_long = "a" * 101
        with pytest.raises(ValueError, match="too long"):
            validate_slug(too_long)

    def test_hyphens_allowed_in_middle(self):
        assert validate_slug("my-long-world-name") == "my-long-world-name"
        assert validate_slug("test-123-abc") == "test-123-abc"


class TestLibraryOfTheDownloadedApp:
    @pytest.fixture
    def folders(self, tmp_path, monkeypatch):
        """Where the app is, where it is started from and the user's own folder."""
        for name in ("app", "started", "home"):
            (tmp_path / name).mkdir()
        monkeypatch.delenv("LIVING_STORYWORLD_ROOT")
        monkeypatch.setattr("sys.frozen", True, raising=False)
        monkeypatch.setattr("sys.executable", str(tmp_path / "app" / "LivingStoryworld.exe"))
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
        monkeypatch.chdir(tmp_path / "started")
        return tmp_path

    def test_it_is_next_to_the_app(self, folders):
        assert resolve_storage_root() == folders / "app"
        self.add_world(folders / "started")
        self.add_world(folders / "app")
        assert resolve_storage_root() == folders / "app"

    @pytest.mark.parametrize("place", ["started", "home/Living Storyworld"])
    def test_one_from_before_is_found_even_if_there_is_an_empty_one_next_to_the_app(self, folders, place):
        (folders / "app" / "worlds").mkdir()
        self.add_world(folders / place)
        assert resolve_storage_root() == folders / place

    def test_it_is_in_the_users_folder_if_the_app_is_in_a_protected_one(self, folders):
        """A folder that is gone refuses new files on every system, and with every account."""
        (folders / "app").rmdir()
        assert resolve_storage_root() == folders / "home" / "Living Storyworld"

    @staticmethod
    def add_world(folder):
        (folder / "worlds" / "harbor").mkdir(parents=True)
        (folder / "worlds" / "harbor" / "world.json").write_text("{}")


def test_new_worlds_get_a_free_folder_name(tmp_path, monkeypatch):
    monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", tmp_path)
    for title, slug in (("\u6d77", "world"), ("\u661f", "world-2"), ("Lake", "lake"), ("Lake", "lake-2")):
        with new_world(title) as (name, _):
            assert name == slug
    with new_world("a" * 200) as (name, _):
        assert validate_slug(name)


def test_a_folder_name_is_never_used_again(tmp_path, monkeypatch):
    """A page that still shows a deleted world would change the new one."""
    monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", tmp_path)
    with new_world("Lake") as (name, _):
        assert not (tmp_path / name).exists()
    (tmp_path / name).rmdir()
    with new_world("Lake") as (name, _):
        assert name == "lake-2"
    with pytest.raises(FileExistsError), new_world("Pond", slug="lake"):
        pass
    # A world that could not be made leaves its name to the next one.
    for slug in (None, "pier"):
        with pytest.raises(OSError, match="No space"), new_world("Pier", slug):
            raise OSError(28, "No space left on device")
    with new_world("Pier") as (name, _):
        assert name == "pier"
    assert sorted(folder.name for folder in tmp_path.iterdir()) == [".locks", "lake-2", "pier"]


def test_a_world_that_comes_in_its_place_meanwhile_is_not_touched(tmp_path, monkeypatch):
    monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", tmp_path)
    with pytest.raises(OSError), new_world("Lake") as (name, folder):
        (folder / "world.json").write_text("new")
        (tmp_path / name).mkdir()
        (tmp_path / name / "world.json").write_text("old")
    assert [folder.name for folder in tmp_path.iterdir() if folder.name != ".locks"] == ["lake"]
    assert (tmp_path / "lake" / "world.json").read_text() == "old"


def test_two_programs_cannot_make_the_same_world(tmp_path, monkeypatch):
    monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", tmp_path)
    with new_world("Lake") as (first, _), new_world("Lake") as (second, _):
        assert (first, second) == ("lake", "lake-2")
        for slug in ("lake", "lake-2"):
            with pytest.raises(FileExistsError), new_world("Lake", slug=slug):
                pass


def test_only_one_program_at_a_time_can_change_a_world(tmp_path):
    """The second one is a real process, since a lock may not count within one."""
    code = """
import sys
from living_storyworld.storage import WorldBusyError, WorldLock
try:
    with WorldLock("harbor"):
        print("free")
except WorldBusyError:
    print("busy")
"""

    def other_program():
        environment = {**os.environ, "LIVING_STORYWORLD_ROOT": str(tmp_path)}
        return subprocess.run([sys.executable, "-c", code], env=environment, capture_output=True, text=True).stdout.strip()

    with patch("living_storyworld.storage.WORLDS_DIR", tmp_path / "worlds"):
        with WorldLock("harbor"):
            assert other_program() == "busy"
            with WorldLock("lake"), pytest.raises(WorldBusyError):
                WorldLock("harbor")
        assert other_program() == "free"
        with WorldLock("harbor"):
            pass


def test_atomic_save_retains_previous_json_on_replace_failure(tmp_path):
    path = tmp_path / "world.json"
    write_json(path, {"chapter": 1})
    with patch(
        "living_storyworld.storage.os.replace", side_effect=OSError("disk error")
    ):
        with pytest.raises(OSError):
            write_json(path, {"chapter": 2})
    assert read_json(path) == {"chapter": 1}
    assert list(tmp_path.iterdir()) == [path]


def test_waits_for_a_file_that_is_open_elsewhere(tmp_path):
    path = tmp_path / "world.json"
    refusals = [PermissionError("in use")] * 3
    with patch("living_storyworld.storage.time.sleep") as sleep:
        with patch("living_storyworld.storage.os.replace", side_effect=[*refusals, None]) as busy:
            write_json(path, {"chapter": 1})
        assert busy.call_count == 4 and sleep.call_count == 3
        write_json(path, {"chapter": 2})
        with patch.object(Path, "read_text", autospec=True, side_effect=[*refusals, '{"chapter": 2}']):
            assert read_json(path) == {"chapter": 2}
        with patch("living_storyworld.storage.os.replace", side_effect=PermissionError("read only")):
            with pytest.raises(PermissionError):
                write_json(path, {"chapter": 3})
    assert read_text(path) == '{\n  "chapter": 2\n}'


def test_atomic_save_retains_previous_json_on_serialization_failure(tmp_path):
    path = tmp_path / "world.json"
    write_json(path, {"chapter": 1})
    with pytest.raises(TypeError):
        write_json(path, {"chapter": object()})
    assert read_json(path) == {"chapter": 1}
