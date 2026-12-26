"""What the library and the reader know about a world: pictures, colors and the reader's place."""

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from living_storyworld.api import chapters
from living_storyworld.api.chapter_progress import ChapterProgress
from living_storyworld.api.world_operations import active_world_operations
from living_storyworld.models import Chapter, Character, Location
from living_storyworld.palette import mood_palette
from living_storyworld.pictures import trim_paper
from living_storyworld.webapp import app
from living_storyworld.world import load_world, save_world


@pytest.fixture
def world(stored_world, monkeypatch):
    """A world with two chapters, the first one with a blue picture."""
    cfg, state, base = stored_world
    monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
    Image.new("RGB", (1344, 768), "#28486a").save(base / "media/scenes/scene-0001-a.png")
    for number, words in ((1, 460), (2, 1000)):
        (base / f"chapters/{number}.md").write_text("word " * words, encoding="utf-8")
    state.chapters = [
        Chapter(number=1, title="One", filename="1.md", scene_filename="scene-0001-a.png"),
        Chapter(number=2, title="Two", filename="2.md", scene_filename=""),
    ]
    save_world(cfg.slug, cfg, state)
    return base


@pytest.fixture
def client():
    return TestClient(app)


class TestReading:
    def test_the_library_says_where_to_continue(self, client, world):
        def listed():
            return client.get("/api/worlds").json()[0]

        assert listed()["resume"] == {"chapter": 1, "title": "One", "minutes": 2}
        assert listed()["last_read"] is None and not listed()["new_chapter"]
        assert client.put("/api/worlds/harbor/reading", json={"chapter": 2, "place": 0.5}).status_code == 204
        assert listed()["resume"] == {"chapter": 2, "title": "Two", "minutes": 3}
        assert client.get("/api/worlds/harbor").json()["reading"] == {"chapter": 2, "place": 0.5}

    def test_a_finished_chapter_leads_to_the_next_one(self, client, world):
        for place, resume in (
            ((1, 0.98), {"chapter": 2, "title": "Two", "minutes": 5}),
            ((2, 1), {"chapter": 2, "title": "Two", "minutes": 0}),
        ):
            client.put("/api/worlds/harbor/reading", json={"chapter": place[0], "place": place[1]})
            assert client.get("/api/worlds").json()[0]["resume"] == resume

    def test_a_chapter_written_meanwhile_is_new(self, client, world):
        client.put("/api/worlds/harbor/reading", json={"chapter": 2, "place": 1})
        cfg, state, dirs = load_world("harbor")
        state.chapters.append(Chapter(number=3, title="Three", filename="3.md"))
        save_world("harbor", cfg, state, dirs)
        assert client.get("/api/worlds").json()[0]["new_chapter"]
        client.put("/api/worlds/harbor/reading", json={"chapter": 3, "place": 0})
        assert not client.get("/api/worlds").json()[0]["new_chapter"]

    def test_the_world_read_last_comes_first(self, client, world):
        for title in ("Alder", "Birch"):
            assert client.post("/api/worlds", json={"title": title, "theme": "Trees"}).status_code == 200
        client.put("/api/worlds/alder/reading", json={"chapter": 0})
        assert client.get("/api/worlds").json()[0]["slug"] == "alder"
        assert client.get("/api/worlds").json()[0]["resume"] is None

    def test_a_place_in_a_deleted_chapter_starts_over(self, client, world):
        client.put("/api/worlds/harbor/reading", json={"chapter": 7, "place": 0.9})
        assert client.get("/api/worlds").json()[0]["resume"] == {"chapter": 1, "title": "One", "minutes": 2}

    def test_a_damaged_file_does_not_hide_the_world(self, client, world):
        for damaged in ("{", "[]", '{"chapter": 1}'):
            (world / "reading.json").write_text(damaged)
            assert client.get("/api/worlds").json()[0]["last_read"] is None

    def test_worlds_being_written_are_marked(self, client, world):
        assert not client.get("/api/worlds").json()[0]["writing"]
        chapters.active_jobs["job"] = ChapterProgress("harbor", "job")
        active_world_operations["harbor"] = "job"
        assert client.get("/api/worlds").json()[0]["writing"]


class TestPictures:
    @pytest.mark.parametrize(
        "blank, size",
        [
            ((20, 10, 180, 90), (160, 80)),  # Paper on all sides
            ((20, 10, 200, 100), (200, 100)),  # A corner without
            ((0, 40, 200, 100), (200, 100)),  # A bright sky
            ((90, 45, 110, 55), (160, 80)),  # More than a tenth stays
        ],
    )
    def test_blank_paper_around_a_picture_is_cut_off(self, tmp_path, blank, size):
        picture = Image.new("RGB", (200, 100), (250, 248, 240))
        picture.paste((40, 60, 90), blank)
        picture.save(tmp_path / "scene.png")
        trim_paper(tmp_path / "scene.png")
        assert Image.open(tmp_path / "scene.png").size == size

    def test_colors_come_from_the_pictures_or_the_mood(self, client, world):
        from_picture = client.get("/api/worlds/harbor").json()["colors"]
        assert from_picture == client.get("/api/worlds").json()[0]["colors"]
        cfg, state, dirs = load_world("harbor")
        state.chapters[0].scene_filename = ""
        save_world("harbor", cfg, state, dirs)
        assert client.get("/api/worlds/harbor").json()["colors"] == mood_palette(cfg.preset).to_dict() != from_picture

    def test_a_damaged_picture_leaves_the_mood(self, client, world):
        (world / "media/scenes/scene-0001-a.png").write_bytes(b"not a picture")
        assert client.get("/api/worlds").json()[0]["colors"] == mood_palette("cozy-adventure").to_dict()

    def test_small_copies(self, client, world):
        response = client.get("/api/worlds/harbor/images/small/scenes/scene-0001-a.png")
        assert response.headers["content-type"] == "image/jpeg" and "immutable" in response.headers["cache-control"]
        with Image.open(world / "media/small/scene-0001-a.jpg") as small:
            assert small.size == (640, 366)
        for missing in ("scenes/gone.png", "../world.json", "..%2Fconfig.json", "index.json"):
            assert client.get(f"/api/worlds/harbor/images/small/{missing}").status_code == 404

    def test_deleting_a_chapter_deletes_its_small_copy(self, client, world):
        cfg, state, dirs = load_world("harbor")
        state.chapters.pop()
        save_world("harbor", cfg, state, dirs)
        client.get("/api/worlds/harbor/images/small/scenes/scene-0001-a.png")
        client.delete("/api/worlds/harbor/chapters/1")
        assert not list((world / "media/small").iterdir())

    def test_the_reader_can_go_back_to_the_picture_before(self, client, world, monkeypatch):
        from living_storyworld.providers.image import ImageGenerationResult

        new = world / "media/scenes/revisions/x/scene-0001-b.png"
        result = ImageGenerationResult(new, "comfyui", "workflow", 0.0)
        monkeypatch.setattr("living_storyworld.api.images.illustrate", lambda *args: result)
        previous = "/api/worlds/harbor/images/1/previous"
        assert client.put(previous).status_code == 404
        drawn = client.post("/api/worlds/harbor/images", json={"chapter": 1, "prompt": "Harbor"}).json()["scene"]
        assert drawn.endswith("revisions/x/scene-0001-b.png")
        assert client.get("/api/worlds/harbor").json()["chapters"][0]["has_previous_scene"]
        assert client.put(previous).json()["scene"].endswith("scenes/scene-0001-a.png")
        assert client.put(previous).json()["scene"] == drawn


class TestSearch:
    @pytest.fixture
    def search(self, client, world):
        cfg, state, dirs = load_world("harbor")
        state.characters["bryn"] = Character(id="bryn", name="Bryn Vell", portrait="b.png")
        state.locations["pier"] = Location(id="pier", name="The Pier")
        save_world("harbor", cfg, state, dirs)
        text = "# Two\n\n" + "Rain fell on the roof. " * 10 + "Bryn found the\nbrass key under the mat. " + "It was cold. " * 10
        (world / "chapters/2.md").write_text(text, encoding="utf-8")

        def found(query):
            return client.get("/api/search", params={"q": query}).json()

        return found

    def test_finds_every_kind_of_thing_by_name(self, search):
        scene = "/worlds/harbor/media/scenes/scene-0001-a.png"
        for query, kind, name, picture in (
            ("HARB", "world", "Harbor", scene),
            ("one", "chapter", "One", scene),
            ("vell", "person", "Bryn Vell", "/worlds/harbor/media/portraits/b.png"),
            ("pier", "place", "The Pier", None),
        ):
            hit = search(query)[0]
            assert (hit["kind"], hit["name"], hit["picture"]) == (kind, name, picture)
            assert (hit["slug"], hit["world"]) == ("harbor", "Harbor")

    def test_finds_passages_with_the_words_around_them(self, search):
        (hit,) = search("the brass  KEY")
        assert (hit["kind"], hit["chapter"], hit["name"]) == ("text", 2, "Two")
        assert "Bryn found the brass key under the mat." in hit["passage"]
        assert len(hit["passage"]) < 140 and hit["passage"][0] != " "

    def test_names_come_before_passages(self, search):
        assert [hit["kind"] for hit in search("bryn")] == ["person", "text"]

    def test_finds_nothing(self, search):
        assert search("dragon") == [] and search("  ") == []
