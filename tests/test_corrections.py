"""Correcting what the story remembers, now and wherever it is stored."""

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from living_storyworld.api.world_operations import world_operation
from living_storyworld.corrections import NameTakenError, correct, forget
from living_storyworld.memory import people_of, renaming, story_so_far
from living_storyworld.models import Chapter, ChapterVersion, Character, Location, WorldState
from living_storyworld.versions import use_version
from living_storyworld.webapp import app
from living_storyworld.world import load_world, save_world


def person(name, **details):
    return Character(id=name.lower().replace(" ", "-"), name=name, **details)


def entities(*people, places=()):
    return WorldState(
        characters={item.id: item for item in people}, locations={item.id: item for item in places}
    ).entities()


def story(*people, places=(), chapters=()):
    return WorldState.from_dict({**entities(*people, places=places), "chapters": [item.to_dict() for item in chapters]})


def chapter(number, *cast, before=None, versions=(), **details):
    return Chapter(
        number=number,
        title=f"Chapter {number}",
        filename=f"chapter-{number:04}.md",
        characters_in_scene=list(cast),
        entity_context=before,
        other_versions=list(versions),
        **details,
    )


def stored(state, field, person_id="tomas", kind="characters"):
    """What each copy says: before every chapter, then after its other versions."""
    copies = [copy for item in state.chapters for copy in (item.entity_context, *(v.after for v in item.other_versions))]
    return [copy[kind][person_id][field] if person_id in copy[kind] else None for copy in copies if copy]


class TestCorrect:
    def test_a_mistake_is_gone_from_every_copy_that_has_it(self):
        wrong, right = "Ines's son", "Ines's brother"
        state = story(
            person("Tomas", description=wrong),
            chapters=[
                chapter(1, "Tomas", before=entities()),
                chapter(
                    2,
                    "Tomas",
                    before=entities(person("Tomas", description=wrong)),
                    versions=[
                        ChapterVersion(chapter(2, "Tomas"), entities(person("Tomas", description=wrong))),
                        ChapterVersion(chapter(2, "Tomas"), entities(person("Tomas", description="A stranger"))),
                    ],
                ),
            ],
        )
        correct(state, "characters", "tomas", {"name": "Tomas", "description": right})
        assert state.characters["tomas"].description == right
        assert stored(state, "description") == [None, right, right, "A stranger"]

    def test_a_status_is_only_corrected_for_its_chapter(self):
        hurt = person("Tomas", status="hurt", last_seen=2)
        earlier = person("Tomas", status="hurt", last_seen=1)
        state = story(hurt, chapters=[chapter(2, "Tomas", before=entities(earlier)), chapter(3, before=entities(hurt))])
        correct(state, "characters", "tomas", {"status": "well again"})
        assert stored(state, "status") == ["hurt", "well again"]

    def test_details_can_be_cleared(self):
        state = story(person("Tomas", description="A ghost", looks="see-through"))
        correct(state, "characters", "tomas", {"description": None})
        assert (state.characters["tomas"].description, state.characters["tomas"].looks) == (None, "see-through")

    def test_someone_else_with_the_id_in_another_version_is_left_alone(self):
        other = Character(id="tomas", name="Tomas Reed", description="A sailor")
        state = story(
            person("Tomas", description="A baker"),
            chapters=[chapter(1, "Tomas", versions=[ChapterVersion(chapter(1, "Tomas Reed"), entities(other))])],
        )
        forget(state, "characters", "tomas")
        assert not state.characters and state.chapters[0].other_versions[0].after == entities(other)

    def test_going_back_to_a_version_keeps_the_correction(self):
        tomas = person("Tomas", description="Ines's son", looks="a boy", last_seen=1)
        state = story(
            tomas, chapters=[chapter(1, "Tomas", versions=[ChapterVersion(chapter(1, "Tomas"), entities(tomas))])]
        )
        state.chapters[0].version = 2
        correct(state, "characters", "tomas", {"name": "Tomás", "description": "Ines's brother", "looks": "a man"})
        use_version(state, 1)
        again = state.characters["tomas"]
        assert (again.name, again.description, again.looks) == ("Tomás", "Ines's brother", "a man")
        assert people_of(state.chapters[0], state) == [again]


class TestRename:
    def test_the_chapters_and_the_notes_get_the_new_name(self):
        state = story(
            person("Tomas Vale", status="At the mill"),
            person("Ines", description="Tomas's sister", status="With Tomas Vale"),
            places=[Location(id="mill", name="The Mill", description="Where Tomas works")],
            chapters=[
                chapter(1, "Tomas", "Ines", summary="Tomas meets Ines.", image_prompt="Tomas Vale waves."),
                chapter(2, "Ines", before=entities(person("Tomas Vale"), person("Ines", description="Tomas's sister"))),
            ],
        )
        correct(state, "characters", "tomas-vale", {"name": "Anton Vale"})
        first = state.chapters[0]
        assert [item.name for item in people_of(first, state)] == ["Anton Vale", "Ines"]
        assert (first.summary, first.image_prompt) == ("Anton meets Ines.", "Anton Vale waves.")
        ines = state.characters["ines"]
        assert (ines.description, ines.status) == ("Anton's sister", "With Anton Vale")
        assert state.locations["mill"].description == "Where Anton works"
        assert stored(state, "name", "tomas-vale") == ["Anton Vale"]
        assert stored(state, "description", "ines") == ["Anton's sister"]

    def test_nobody_else_drops_out_of_a_chapter(self):
        state = story(person("Tom Hale"), person("The Boy"), chapters=[chapter(1, "Tom", "The Boy")])
        correct(state, "characters", "the-boy", {"name": "Tom Reed"})
        assert [item.name for item in people_of(state.chapters[0], state)] == ["Tom Hale", "Tom Reed"]

    @pytest.mark.parametrize(
        "old, new, text, expected",
        [
            ("Bryn", "Bryn Vale", "Bryn waits. Bryn Vale waits. Brynhild sleeps.", "Bryn Vale waits. Bryn Vale waits. Brynhild sleeps."),
            ("The Keeper", "Mara Vale", "The Keeper waits. Tomas sees the Keeper.", "Mara Vale waits. Tomas sees Mara Vale."),
            ("The Keeper", "The Watcher", "Tomas sees the Keeper.", "Tomas sees the Watcher."),
            ("Keeper", "The Keeper", "Tomas sees the Keeper.", "Tomas sees the Keeper."),
            ("Captain Bryn", "Captain Bren", "Captain Bryn waits for Bryn.", "Captain Bren waits for Bren."),
            ("Captain Bryn", "Mara Vale", "Bryn's hat", "Mara Vale's hat"),
            ("Zoë (the cook)", "Zoë", "Zoë (the cook) sings.", "Zoë sings."),
            ("", "Mara", "The end.", "The end."),
        ],
    )
    def test_puts_a_name_into_a_text(self, old, new, text, expected):
        entry = Character(id="x", name=old)
        assert renaming(entry, new, [entry])(text) == expected

    def test_a_surname_that_two_people_have_stays(self):
        bryn, tomas = person("Bryn Vale"), person("Tomas Vale")
        assert renaming(bryn, "Mara Stone", [bryn, tomas])("Bryn and Vale") == "Mara and Vale"

    def test_a_place_changes_only_as_a_whole(self):
        mill = Location(id="mill", name="Old Mill")
        assert renaming(mill, "The Forge", [])("The Old Mill, the Old Mill, a Mill") == "The Forge, the Forge, a Mill"


class TestJoin:
    def test_a_taken_name_is_refused(self):
        state = story(person("Ines"), person("The Baker"))
        before = state.to_dict()
        with pytest.raises(NameTakenError, match="The name Ines is already taken"):
            correct(state, "characters", "the-baker", {"name": "ines"})
        assert state.to_dict() == before

    def test_two_people_become_one(self):
        baker = person("The Baker", description="Sells bread", looks="floury", portrait="b.png", status="asleep", last_seen=3)
        ines = person("Ines", description="Tomas's sister", last_seen=2)
        state = story(
            ines,
            baker,
            chapters=[
                chapter(1, "The Baker", before=entities(), summary="The Baker opens."),
                chapter(2, "Ines", "The Baker", before=entities(person("The Baker", description="Sells bread"))),
                chapter(3, "The Baker", before=entities(ines, baker)),
            ],
        )
        correct(state, "characters", "the-baker", {"name": "ines"}, join=True)
        assert list(state.characters) == ["ines"]
        one = state.characters["ines"]
        assert (one.name, one.description, one.looks) == ("Ines", "Tomas's sister", "floury")
        assert (one.portrait, one.status, one.last_seen) == ("b.png", "asleep", 3)
        assert [item.characters_in_scene for item in state.chapters] == [["Ines"]] * 3
        assert state.chapters[0].summary == "Ines opens."
        # Before the second chapter, only the baker was there.
        assert [entry["name"] for entry in state.chapters[1].entity_context["characters"].values()] == ["Ines"]
        assert list(state.chapters[2].entity_context["characters"]) == ["ines"]

    def test_a_detail_changed_at_the_same_time_wins(self):
        state = story(person("Ines", description="A sister", looks="tall"), person("Baker", description="Sells bread"))
        correct(state, "characters", "baker", {"name": "Ines", "description": "Tomas's sister, a baker"}, join=True)
        assert state.characters["ines"].description == "Tomas's sister, a baker"
        assert state.characters["ines"].looks == "tall"

    def test_places_can_be_joined(self):
        state = story(places=[Location(id="mill", name="The Mill"), Location(id="old", name="Ruin", description="Burnt")])
        correct(state, "locations", "old", {"name": "Mill"}, join=True)
        assert state.locations == {"mill": Location(id="mill", name="The Mill", description="Burnt")}


def test_someone_forgotten_is_gone_from_the_chapters_and_every_copy():
    ghost, ines = person("The Ghost"), person("Ines")
    version = ChapterVersion(chapter(2, "Ghost", "Ines"), entities(ghost, ines))
    state = story(
        ghost,
        ines,
        chapters=[chapter(1, "The Ghost", "Ines", "A crowd"), chapter(2, before=entities(ghost), versions=[version])],
    )
    forget(state, "characters", "the-ghost")
    assert list(state.characters) == ["ines"]
    assert state.chapters[0].characters_in_scene == ["Ines", "A crowd"]
    second = state.chapters[1]
    assert second.entity_context["characters"] == {}
    assert list(second.other_versions[0].after["characters"]) == ["ines"]
    assert second.other_versions[0].chapter.characters_in_scene == ["Ines"]


class TestApi:
    @pytest.fixture
    def send(self, stored_world, monkeypatch):
        cfg, _, base = stored_world
        monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
        state = story(
            person("Tomas", description="Ines's son", last_seen=1),
            person("Ines", portrait="ines.png"),
            places=[Location(id="mill", name="The Mill")],
            chapters=[chapter(1, "Tomas", "Ines", summary="Tomas is Ines's son.")],
        )
        save_world(cfg.slug, cfg, state)
        portraits = base / "media" / "portraits"
        portraits.mkdir(parents=True)
        (portraits / "ines.png").write_bytes(b"")
        client = TestClient(app)
        return lambda method, path, **body: client.request(
            method, f"/api/worlds/{cfg.slug}/{path}", **({"json": body} if body else {})
        )

    def test_the_next_chapter_is_told_the_corrections(self, send, stored_world):
        assert send("PUT", "characters/tomas", name="Tomas", description=" Ines's\nbrother ").status_code == 204
        assert send("PUT", "characters/tomas", status="at sea").status_code == 204
        assert send("PUT", "locations/mill", name="The Forge", description="Cold").status_code == 204
        assert send("PUT", "chapters/1/summary", summary=" Tomas is Ines's brother. ").status_code == 204
        state = load_world("harbor")[1]
        told = story_so_far(state, stored_world[2] / "chapters", "", 10_000)
        assert "- Tomas: Ines's brother After chapter 1: at sea\n" in told
        assert "- The Forge: Cold" in told and "Tomas is Ines's brother." in told and "son" not in told

    def test_forgetting_someone_deletes_their_portrait(self, send, stored_world):
        assert send("DELETE", "characters/ines").status_code == 204
        assert send("DELETE", "locations/mill").status_code == 204
        state = load_world("harbor")[1]
        assert list(state.characters) == ["tomas"] and not state.locations
        assert not list((stored_world[2] / "media" / "portraits").iterdir())

    def test_a_taken_name_needs_a_yes(self, send):
        refused = send("PUT", "characters/tomas", name="Ines")
        assert refused.status_code == 409 and "already taken" in refused.json()["detail"]
        assert send("PUT", "characters/tomas", name="Ines", join=True).status_code == 204
        assert list(load_world("harbor")[1].characters) == ["ines"]

    @pytest.mark.parametrize(
        "path, body, status",
        [
            ("characters/nobody", {"name": "Bryn"}, 404),
            ("locations/tomas", {"name": "Bryn"}, 404),
            ("chapters/9/summary", {"summary": "Nothing"}, 404),
            ("characters/tomas", {"name": " "}, 400),
            ("chapters/1/summary", {"summary": " "}, 400),
            ("characters/tomas", {"looks": "x" * 2001}, 422),
        ],
    )
    def test_says_what_is_wrong(self, send, path, body, status):
        before = load_world("harbor")[1].to_dict()
        assert send("PUT", path, **body).status_code == status
        assert load_world("harbor")[1].to_dict() == before

    def test_waits_until_a_chapter_is_written(self, send):
        with world_operation("harbor"):
            for path in ("characters/tomas", "locations/mill"):
                assert send("PUT", path, name="Bryn").status_code == send("DELETE", path).status_code == 409
            assert send("PUT", "chapters/1/summary", summary="Nothing").status_code == 409

    def test_ids_from_older_worlds_can_be_anything(self, send, stored_world):
        cfg, state, _ = stored_world
        for number, entry_id in enumerate(("npc:mara", "mara/vell", "mara#1/portrait")):
            state.characters[entry_id] = Character(id=entry_id, name=f"Mara {number}", previous_portrait="old.png")
        save_world(cfg.slug, cfg, state)
        for entry_id in list(state.characters):
            path = f"characters/{quote(entry_id, safe='')}"
            assert send("PUT", path, description="A pilot").status_code == 204
            assert load_world(cfg.slug)[1].characters[entry_id].description == "A pilot"
            assert send("DELETE", path).status_code == 204
        assert not load_world(cfg.slug)[1].characters


def test_a_chapter_from_an_old_world_keeps_its_better_summary():
    old = {"number": 1, "title": "One", "filename": "1.md", "summary": "The first words", "ai_summary": "What happens"}
    assert Chapter.from_dict(old).summary == "What happens"
    assert Chapter.from_dict({**old, "ai_summary": None}).summary == "The first words"
