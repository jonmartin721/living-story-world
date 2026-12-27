"""What the library and the reader know about a world: pictures, colors and the reader's place."""

import json
import re
import shutil
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from living_storyworld.api import chapters
from living_storyworld.api.chapter_progress import ChapterProgress
from living_storyworld.api.world_operations import active_world_operations
from living_storyworld.models import Chapter, Character, Location
from living_storyworld.palette import mood_palette
from living_storyworld.pictures import small_copy, trim_paper
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.reading import save_reading
from living_storyworld.storage import delete_leftovers, deleted_name
from living_storyworld.webapp import app
from living_storyworld.world import DamagedWorldError, load_world, save_world
from tests.conftest import LoadedPage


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
    return LoadedPage(app)


def test_a_chapters_people_have_their_full_names(client, world):
    cfg, state, dirs = load_world("harbor")
    state.characters = {key: Character(id=key, name=name) for key, name in (("ines", "Captain Ines"), ("bo", "Bo"))}
    state.chapters[0].characters_in_scene = ["Ines", "Bo", "A gull"]
    save_world("harbor", cfg, state, dirs)
    assert client.get("/api/worlds/harbor").json()["chapters"][0]["characters_in_scene"] == ["Captain Ines", "Bo"]


def test_reading_a_deleted_world_does_not_bring_its_folder_back(client, world):
    assert client.delete("/api/worlds/harbor").status_code == 200
    with pytest.raises(DamagedWorldError):
        load_world("harbor")
    assert not world.exists()
    assert client.put("/api/worlds/harbor/reading", json={"chapter": 1}).status_code == 404
    assert client.post("/api/worlds", json={"title": "Harbor", "theme": "Boats"}).status_code == 200


def test_a_late_bookmark_does_not_bring_a_deleted_world_back(client, world):
    _, state, _ = load_world("harbor")
    assert client.delete("/api/worlds/harbor").status_code == 200
    with pytest.raises(FileNotFoundError):
        save_reading(world, state, 1, 0.5)
    assert not world.exists()


def test_a_world_that_could_not_be_deleted_stays_whole(client, world, monkeypatch):
    monkeypatch.setattr("living_storyworld.storage.time.sleep", lambda seconds: None)
    before = sorted(world.rglob("*"))
    with patch.object(Path, "rename", side_effect=PermissionError("in use")):
        answer = client.delete("/api/worlds/harbor")
    assert answer.status_code == 409 and "Another program has a file of this world open" in answer.json()["detail"]
    assert sorted(world.rglob("*")) == before


def test_a_chapter_does_not_take_the_file_of_another_one_with_it(client, world):
    """In a damaged world.json, two chapters can have the same file."""
    cfg, state, dirs = load_world("harbor")
    state.chapters[1].filename = "1.md"
    save_world("harbor", cfg, state, dirs)
    assert client.delete("/api/worlds/harbor/chapters/2").status_code == 200
    assert (world / "chapters/1.md").exists()


@pytest.mark.parametrize("content, problem", [(None, "is missing"), (b"\xff\xfe\xff", "can't be read")])
def test_a_chapter_without_its_text_says_where_it_should_be(client, world, content, problem):
    file = world / "chapters/1.md"
    file.unlink() if content is None else file.write_bytes(content)
    assert client.get("/api/worlds/harbor").status_code == 200
    answer = client.get("/api/worlds/harbor/chapters/1/content")
    assert answer.status_code == 404 and problem in answer.json()["detail"] and str(file) in answer.json()["detail"]
    assert client.get("/api/worlds/harbor/chapters/2/content").status_code == 200


def test_nothing_of_a_deleted_world_stays(client, world, monkeypatch):
    (world / "chapters/1.md").chmod(stat.S_IREAD)
    assert client.delete("/api/worlds/harbor").status_code == 200
    assert not list(world.parent.glob(".deleted-*"))
    left, backup = world.parent / deleted_name(), world.parent / ".deleted-backup"
    for folder in (left, backup):
        folder.mkdir()
        (folder / "1.md").write_text("The app was closed while it deleted this, or somebody put it here")
    delete_leftovers()
    assert not left.exists() and (backup / "1.md").exists()


def test_nothing_can_change_a_world_while_it_is_deleted(client, world, monkeypatch):
    answers = []

    def rename(folder, target):
        answers.append(client.post("/api/worlds/harbor/chapters", json={}).status_code)
        return move(folder, target)

    move = Path.rename
    monkeypatch.setattr(Path, "rename", rename)
    assert client.delete("/api/worlds/harbor").status_code == 200
    assert answers == [409]
    assert not world.exists()


class TestFolders:
    def test_a_copied_folder_is_a_world_of_its_own(self, client, world):
        shutil.copytree(world, world.with_name("backup"))
        assert {item["slug"] for item in client.get("/api/worlds").json()} == {"harbor", "backup"}
        assert client.get("/api/worlds/backup").json()["config"]["slug"] == "backup"
        assert client.delete("/api/worlds/backup").status_code == 200
        assert client.get("/api/worlds/harbor").status_code == 200

    @pytest.mark.parametrize(
        "name, content, problem",
        [
            ("world.json", "{", "Its world.json is damaged."),
            ("world.json", '{"chapters": [{"number": 1}]}', "Its world.json is damaged."),
            ("world.json", '{"characters": []}', "Its world.json is damaged."),
            ("world.json", '"oops"', "Its world.json is damaged."),
            ("config.json", "[]", "Its config.json is damaged."),
            ("world.json", None, "Its world.json is missing."),
        ],
    )
    def test_the_library_says_which_worlds_it_cannot_open(self, client, world, name, content, problem):
        (world / name).unlink() if content is None else (world / name).write_text(content)
        title = "harbor" if name == "config.json" else "Harbor"
        assert client.get("/api/worlds").json() == [{"title": title, "folder": str(world), "problem": problem}]
        answer = client.get("/api/worlds/harbor")
        assert (answer.status_code, answer.json()["detail"]) == (409, f"This world can't be opened. {problem}")

    def test_the_library_says_which_value_is_wrong(self, client, world):
        config = json.loads((world / "config.json").read_text(encoding="utf-8"))
        (world / "config.json").write_text(json.dumps({**config, "title": 1984, "theme": None}))
        (damaged,) = client.get("/api/worlds").json()
        assert damaged["problem"] == "Its config.json has a wrong value for title and theme."

    def test_the_library_explains_a_name_it_cannot_use(self, client, world):
        copy = world.with_name("harbor - Copy")
        shutil.copytree(world, copy)
        readable, other = client.get("/api/worlds").json()
        assert readable["slug"] == "harbor"
        assert other["folder"] == str(copy) and "lowercase letters" in other["problem"]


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
        place = {"chapter": 1, "place": 0.5, "at": "2026-12-01T10:00:00Z", "latest": 1}
        wrong = [{"place": None}, {"place": 7}, {"at": "!"}, {"at": 5}, {"chapter": "1"}, {"latest": None}]
        for damaged in ("{", "[]", '{"chapter": 1}', *(json.dumps({**place, **change}) for change in wrong)):
            (world / "reading.json").write_text(damaged)
            assert client.get("/api/worlds").json()[0]["last_read"] is None

    @pytest.mark.parametrize("at", ["2026-12-01", "20261201T000000Z", "2026-W49-2T01:00+01:00", "2026-12-01T00:00:00.5"])
    def test_every_date_is_one_that_browsers_can_read(self, client, world, at):
        place = {"chapter": 1, "place": 0.5, "at": at, "latest": 1}
        (world / "reading.json").write_text(json.dumps(place))
        last_read = client.get("/api/worlds").json()[0]["last_read"]
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", last_read)

    def test_notes_hidden_in_older_chapters_take_no_time_to_read(self, client, world):
        (world / "chapters/1.md").write_text(f"# One\n\n<!-- {'note ' * 900} -->\n\n{'word ' * 460}", encoding="utf-8")
        assert client.get("/api/worlds").json()[0]["resume"]["minutes"] == 2
        assert client.get("/api/worlds/harbor").json()["chapters"][0]["words"] == 460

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
            ((30, 5, 170, 95), (200, 100)),  # Snow that goes on at the left and right
            ((10, 20, 190, 80), (200, 100)),  # Or above and below
        ],
    )
    def test_blank_paper_around_a_picture_is_cut_off(self, tmp_path, blank, size):
        picture = Image.new("RGB", (200, 100), (250, 248, 240))
        picture.paste((40, 60, 90), blank)
        picture.save(tmp_path / "scene.png")
        trim_paper(tmp_path / "scene.png")
        assert Image.open(tmp_path / "scene.png").size == size

    def test_a_picture_that_is_in_use_only_costs_its_colors_once(self, client, world, monkeypatch):
        def colors():
            return client.get("/api/worlds").json()[0]["colors"]

        cfg, state, dirs = load_world("harbor")
        Image.new("RGB", (1344, 768), "#b03010").save(world / "media/scenes/scene-0002-b.png")
        state.chapters[1].scene_filename = "scene-0002-b.png"
        save_world("harbor", cfg, state, dirs)
        found = {}
        for name, refused in (("neither", ("0001", "0002")), ("blue", ("0002",)), ("both", ())):
            with monkeypatch.context() as patched:

                def busy(base, picture, refused=refused):
                    if picture.name[6:10] in refused:
                        raise PermissionError("in use")
                    return small_copy(base, picture)

                patched.setattr("living_storyworld.pictures.small_copy", busy)
                found[name] = colors()
        assert found["neither"] == mood_palette("cozy-adventure").to_dict()
        assert found["both"] == colors() and found["both"] not in (found["neither"], found["blue"])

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
        Image.new("RGB", (50, 32)).save(world / "media/scenes/tiny.png")
        tiny = client.get("/api/worlds/harbor/images/small/scenes/tiny.png")
        assert Image.open(BytesIO(tiny.content)).size == (50, 32)
        Image.new("RGB", (8, 8)).save(world / "elsewhere.png")
        for missing in ("scenes/gone.png", "..%2Felsewhere.png", "scenes/..%2F..%2Felsewhere.png", "index.json"):
            assert client.get(f"/api/worlds/harbor/images/small/{missing}").status_code == 404

    def test_a_small_copy_is_written_once_when_two_pages_ask_for_it(self, world, monkeypatch):
        written, together = [], threading.Barrier(2, timeout=10)

        def draw(*args):
            together.wait()
            return b"small"

        def write(path, data):
            written.append(path)
            path.write_bytes(data)

        monkeypatch.setattr("living_storyworld.pictures.to_jpeg", draw)
        monkeypatch.setattr("living_storyworld.pictures.write_bytes", write)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: small_copy(world, world / "media/scenes/scene-0001-a.png"), range(2)))
        assert written == [world / "media/small/scene-0001-a.jpg"]

    def test_deleting_a_chapter_deletes_its_small_copy(self, client, world):
        cfg, state, dirs = load_world("harbor")
        state.chapters.pop()
        save_world("harbor", cfg, state, dirs)
        client.get("/api/worlds/harbor/images/small/scenes/scene-0001-a.png")
        client.delete("/api/worlds/harbor/chapters/1")
        assert not list((world / "media/small").iterdir())

    @pytest.mark.parametrize("scene_filename", ["scene-0001-a.png", None])  # Worlds from before 2.0 have none
    def test_the_reader_can_go_back_to_the_picture_before(self, client, world, monkeypatch, scene_filename):
        cfg, state, dirs = load_world("harbor")
        state.chapters[0].scene_filename, state.chapters[0].image_model_used = scene_filename, "old model"
        save_world("harbor", cfg, state, dirs)
        new = world / "media/scenes/revisions/x/scene-0001-b.png"
        result = ImageGenerationResult(new, "comfyui", "workflow", 0.0)
        monkeypatch.setattr("living_storyworld.image.illustrate", lambda *args: result)
        previous = "/api/worlds/harbor/images/1/previous"
        assert client.put(previous).status_code == 404
        drawn = client.post("/api/worlds/harbor/images", json={"chapter": 1, "prompt": "Harbor"}).json()["scene"]
        assert drawn.endswith("revisions/x/scene-0001-b.png")
        assert client.get("/api/worlds/harbor").json()["chapters"][0]["has_previous_scene"]
        for scene, model in (("/worlds/harbor/media/scenes/scene-0001-a.png", "old model"), (drawn, "workflow")):
            assert client.put(previous).json()["scene"] == scene
            chapter = client.get("/api/worlds/harbor").json()["chapters"][0]
            assert (chapter["scene"], chapter["image_model_used"]) == (scene, model)


    def test_nothing_is_drawn_for_a_chapter_that_is_not_there(self, client, world, monkeypatch):
        monkeypatch.setattr("living_storyworld.image.illustrate", lambda *args: pytest.fail("It was drawn"))
        response = client.post("/api/worlds/harbor/images", json={"chapter": 99, "prompt": "The sea"})
        assert (response.status_code, response.json()["detail"]) == (400, "There is no chapter 99.")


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

    def test_searches_the_text_as_the_reader_shows_it(self, search, world):
        text = "<!-- Bryn is a spy -->\n# The Mat\n\nShe *never* said it\u2019s hers.\n\n---\n\n**Nobody** asked."
        (world / "chapters/2.md").write_text(text, encoding="utf-8")
        for query, passage in (
            ("she never said", "She never said it\u2019s hers. Nobody asked."),
            ("it's hers", "She never said it\u2019s hers. Nobody asked."),
            ("spy", None),
            ("the mat", None),
            ("---", None),
        ):
            assert [hit["passage"] for hit in search(query)] == ([passage] if passage else []), query

    def test_people_and_places_come_with_their_id(self, search):
        """They can have the same name."""
        assert [(hit["kind"], hit["id"]) for hit in search("pier")] == [("place", "pier")]
        assert [(hit["kind"], hit["id"]) for hit in search("vell")] == [("person", "bryn")]

    def test_a_person_comes_with_the_first_chapter_they_are_in(self, search):
        assert search("vell")[0]["chapter"] is None
        cfg, state, dirs = load_world("harbor")
        state.chapters[1].characters_in_scene = ["Bryn"]
        save_world("harbor", cfg, state, dirs)
        assert search("vell")[0]["chapter"] == 2

    def test_skips_what_cannot_be_read(self, search, world):
        (world / "chapters/1.md").unlink()
        broken = world.parent / "broken"
        broken.mkdir()
        (broken / "config.json").write_text("{")
        assert [hit["kind"] for hit in search("bryn")] == ["person", "text"]

    def test_finds_nothing(self, search):
        assert search("dragon") == [] and search("  ") == []
