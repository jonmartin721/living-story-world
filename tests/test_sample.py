"""The story that comes with the app."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from living_storyworld import sample
from living_storyworld.sample import SAMPLE, add_sample
from living_storyworld.storage import COPYING, delete_leftovers
from living_storyworld.webapp import app
from living_storyworld.world import load_world


@pytest.fixture
def client(tmp_path, monkeypatch):
    for module in ("sample", "storage", "api.worlds", "api.dependencies"):
        monkeypatch.setattr(f"living_storyworld.{module}.WORLDS_DIR", tmp_path)
    monkeypatch.setattr("living_storyworld.storage.CURRENT_FILE", tmp_path / "current")
    return TestClient(app)


def test_the_sample_becomes_a_world_like_any_other(client, tmp_path):
    slug = client.post("/api/sample").json()["slug"]
    (world,) = client.get("/api/worlds").json()
    assert (world["slug"], world["chapter_count"], world["resume"]["chapter"]) == (slug, 4, 1)
    opened = client.get(f"/api/worlds/{slug}").json()
    assert all(chapter["choices"] and chapter["words"] > 500 for chapter in opened["chapters"])
    pictures = [chapter["scene"].removeprefix(f"/worlds/{slug}/media/") for chapter in opened["chapters"]]
    pictures += [f"portraits/{person['portrait']}" for person in opened["state"]["characters"].values()]
    assert len(pictures) == 12
    for picture in pictures:
        with Image.open(tmp_path / slug / "media" / picture) as image:
            assert image.format == "PNG"
    # Only what is used, and nothing half done
    assert len(list((tmp_path / slug / "media").rglob("*.*"))) == len(pictures) + len(list((tmp_path / slug / "media/small").glob("*")))
    assert client.delete(f"/api/worlds/{slug}").status_code == 200
    assert client.get("/api/worlds").json() == []


def test_the_page_shows_the_picture_and_its_colors(client):
    shown = client.get("/api/sample").json()
    picture = client.get(shown["picture"])
    assert picture.headers["content-type"] == "image/webp" and picture.content[8:12] == b"WEBP"
    assert len(shown["colors"]["dark"]) == len(shown["colors"]["light"]) == 7


def test_it_does_not_replace_a_world_with_the_same_name(client, tmp_path):
    first = add_sample()
    (tmp_path / first / "chapters/chapter-0001.md").write_text("Mine", encoding="utf-8")
    assert add_sample() == f"{first}-2"
    assert (tmp_path / first / "chapters/chapter-0001.md").read_text(encoding="utf-8") == "Mine"


def test_nothing_is_left_when_the_disk_is_full(client, tmp_path):
    with patch.object(sample.Image.Image, "save", side_effect=OSError(28, "No space left on device")):
        with pytest.raises(OSError):
            add_sample()
    assert [path for path in tmp_path.iterdir() if path.name != ".locks"] == []


def test_an_unfinished_copy_is_deleted_at_the_next_start(client, tmp_path):
    (tmp_path / f"{COPYING}1" / "media").mkdir(parents=True)
    assert client.get("/api/worlds").json() == []
    delete_leftovers()
    assert list(tmp_path.iterdir()) == []


def test_the_download_stays_small():
    assert sum(file.stat().st_size for file in SAMPLE.rglob("*") if file.is_file()) < 3_000_000
    assert not list(SAMPLE.rglob("*.png"))


def test_the_story_can_go_on(client):
    slug = add_sample()
    _, state, _ = load_world(slug)
    assert state.next_chapter == 5 and state.chapters[-1].selected_choice_id is None
