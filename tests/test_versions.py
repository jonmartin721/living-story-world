"""Choosing what happens next, rewriting a chapter and going back to an earlier version."""

import asyncio
import json
from contextlib import contextmanager
from unittest.mock import DEFAULT, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from living_storyworld.api.chapters import ChapterGenerateRequest, ChapterRewriteRequest
from living_storyworld.chapter_jobs import StopSignal, run_chapter_job
from living_storyworld.corrections import keep_corrections
from living_storyworld.models import Chapter, ChapterNotes, Character, Choice, GeneratedChapterDraft, WorldState
from living_storyworld.prompts import chapter_messages
from living_storyworld.providers.text import TextGenerationResult
from living_storyworld.settings import UserSettings
from living_storyworld.webapp import app
from living_storyworld.world import load_world, save_world
from tests.conftest import LoadedPage


def notes(*names):
    return ChapterNotes(
        summary=f"About {' and '.join(names)}",
        characters=[{"name": name, "looks": f"{name}'s looks"} for name in names],
        choices=[Choice(id="choice-1", text="Stay"), Choice(id="choice-2", text="Leave")],
    )


@contextmanager
def writing(text, found):
    title = text.split()[0]
    draft = GeneratedChapterDraft(markdown=f"# {title}\n\n{text}", title=title)
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft) as write,
        patch("living_storyworld.chapter_jobs.take_notes", return_value=found),
    ):
        yield write


async def write(slug, text="Bryn waits.", found=None, *, rewrite=None, stop=None, latest=None, **options):
    """Run one chapter job and return its last update and the arguments for the writer."""
    queue = asyncio.Queue()
    request = (ChapterRewriteRequest if rewrite else ChapterGenerateRequest)(no_images=True, **options)
    with writing(text, found or notes("Bryn")) as writer:
        await run_chapter_job(
            slug, request, queue, "job", None, settings=UserSettings(), latest=latest, chapter_num=rewrite, stop=stop
        )
    updates = [queue.get_nowait() for _ in range(queue.qsize())]
    return updates[-1], writer.call_args and writer.call_args.kwargs


@pytest.fixture
def client(stored_world, monkeypatch):
    cfg, state, base = stored_world
    cfg.enable_choices = True
    save_world(cfg.slug, cfg, state)
    monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
    return LoadedPage(app)


class TestVersions:
    @pytest.mark.asyncio
    async def test_the_reader_can_go_back_and_forth(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First try.", notes("Bryn"))
        await write(slug, "Second try.", notes("Olin"), rewrite=1)
        final, _ = await write(slug, "Third try.", notes("Bryn", "Tove"), rewrite=1)
        assert (final["chapter"]["version"], final["chapter"]["version_count"]) == (3, 3)

        for version, title, people in ((1, "First", {"bryn"}), (2, "Second", {"olin"}), (3, "Third", {"bryn", "tove"})):
            chapter = client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": version}).json()
            assert (chapter["title"], chapter["version"], chapter["version_count"]) == (title, version, 3)
            assert client.get(f"/api/worlds/{slug}/chapters/1/content").json()["content"] == f"# {title}\n\n{title} try."
            state = load_world(slug)[1]
            assert set(state.characters) == people
            assert [other.chapter.version for other in state.chapters[0].other_versions] == [
                other for other in (1, 2, 3) if other != version
            ]

    @pytest.mark.asyncio
    async def test_someone_else_does_not_get_the_face_of_who_was_there_before(self, client, stored_world):
        """Ids only have the letters a to z, so these two names lead to the same one."""
        slug = stored_world[0].slug
        mira, oleg = "\u041c\u0438\u0440\u0430", "\u041e\u043b\u0435\u0433"
        await write(slug, "First try.", notes(mira))
        cfg, state, dirs = load_world(slug)
        (person,) = state.characters.values()
        person.looks, person.portrait = "A red coat", "mira.png"
        save_world(slug, cfg, state, dirs)
        await write(slug, "Second try.", notes(oleg), rewrite=1)
        (person,) = load_world(slug)[1].characters.values()
        assert (person.name, person.looks, person.portrait) == (oleg, f"{oleg}'s looks", None)
        assert client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1}).status_code == 200
        (person,) = load_world(slug)[1].characters.values()
        assert (person.name, person.looks, person.portrait) == (mira, "A red coat", "mira.png")

    def test_two_people_with_one_name_keep_their_own_faces(self):
        """Models used to choose the ids, so older worlds can have both."""

        def guards(*looks):
            people = zip(("guard", "gate-guard"), ("Guard", "The Guard"), looks)
            return WorldState(characters={id: Character(id=id, name=name, looks=look) for id, name, look in people})

        earlier = guards("Old", "Old")
        keep_corrections(earlier, guards("Tall", "Short"), 1)
        assert [person.looks for person in earlier.characters.values()] == ["Tall", "Short"]

    @pytest.mark.asyncio
    async def test_looks_stay_as_they_are_now(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First try.", notes("Bryn"))
        await write(slug, "Second try.", notes("Bryn"), rewrite=1)
        cfg, state, dirs = load_world(slug)
        state.characters["bryn"].looks = "a red coat"
        save_world(slug, cfg, state, dirs)
        client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1})
        assert load_world(slug)[1].characters["bryn"].looks == "a red coat"

    @pytest.mark.asyncio
    async def test_corrections_stay_whatever_happens_to_the_chapter(self, client, stored_world):
        slug = stored_world[0].slug

        def fix(**changes):
            answer = client.put(f"/api/worlds/{slug}/characters/bryn", json=changes)
            assert answer.status_code == 204

        def bryn():
            (person,) = load_world(slug)[1].characters.values()
            return person.name, person.description, person.status

        def there(status):
            found = notes("Bryn")
            found.characters[0].update(description="A pilot", status=status)
            return found

        await write(slug, "First.", there("at the pier"))
        fix(name="Brina", description="A smuggler", status="in the harbor")
        # The chapter she first appears in is written again, so everything else about her is new.
        await write(slug, "Second.", there("on a boat"), rewrite=1)
        assert bryn() == ("Brina", "A smuggler", "on a boat")
        client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1})
        assert bryn() == ("Brina", "A smuggler", "in the harbor")
        fix(description="A captain")
        client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 2})
        assert bryn() == ("Brina", "A captain", "on a boat")

        await write(slug, "Third.", there("ashore"), choice_id="choice-1")
        fix(name="Brenna", status="asleep")
        assert bryn() == ("Brenna", "A captain", "asleep")
        assert client.delete(f"/api/worlds/{slug}/chapters/2").status_code == 200
        assert bryn() == ("Brenna", "A captain", "on a boat")

    @pytest.mark.asyncio
    async def test_corrections_stay_when_going_back_past_a_version_without_them(self, client, stored_world):
        slug = stored_world[0].slug
        world = f"/api/worlds/{slug}"

        def use(version):
            assert client.put(f"{world}/chapters/1/version", json={"version": version}).status_code == 200
            state = load_world(slug)[1]
            people = [(person.name, person.description, person.looks) for person in state.characters.values()]
            return people, [place.name for place in state.locations.values()]

        def crowd():
            found = notes("Tomas", "The Baker")
            found.locations.append({"name": "The Mill"})
            return found

        await write(slug, "First.", crowd())
        await write(slug, "Second.", notes("Lea"), rewrite=1)
        await write(slug, "Third.", crowd(), rewrite=1)
        changes = {"name": "Anton", "description": "A miller", "looks": "tall"}
        assert client.put(f"{world}/characters/tomas", json=changes).status_code == 204
        assert client.post(f"{world}/characters/the-baker/join", json={"into": "tomas"}).status_code == 204
        assert client.put(f"{world}/locations/the-mill", json={"name": "The Tower"}).status_code == 204
        alone, corrected = ([("Lea", None, "Lea's looks")], []), ([("Anton", "A miller", "tall")], ["The Tower"])
        for version, expected in ((2, alone), (1, corrected), (2, alone), (3, corrected)):
            assert use(version) == expected

        # What is corrected last counts, also for someone who was set aside before.
        client.put(f"{world}/characters/tomas", json={"description": "A sailor"})
        use(2)
        assert use(1)[0] == [("Anton", "A sailor", "tall")]
        use(2)
        await write(slug, "Fourth.", notes("Lea"), choice_id="choice-1")
        assert client.delete(f"{world}/chapters/2").status_code == 200
        assert use(3)[0] == [("Anton", "A sailor", "tall")]
        # Deleting someone is for good.
        assert client.delete(f"{world}/characters/tomas").status_code == 204
        use(2)
        assert use(1)[0] == []

    @pytest.mark.asyncio
    async def test_the_answer_has_the_names_people_have_now(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First.", notes("Bryn"))
        await write(slug, "Second.", notes("Bryn"), rewrite=1)
        client.put(f"/api/worlds/{slug}/characters/bryn", json={"name": "Orla"})
        answer = client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1}).json()
        assert answer["characters_in_scene"] == ["Orla"]

    @pytest.mark.asyncio
    async def test_deleting_the_chapter_after_going_back_undoes_all_of_it(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First.", notes("Bryn"))
        await write(slug, "Second.", notes("Bryn", "Olin"), choice_id="choice-1")
        await write(slug, "Third.", notes("Bryn", "Tove"), rewrite=2)
        client.put(f"/api/worlds/{slug}/chapters/2/version", json={"version": 1})
        assert client.delete(f"/api/worlds/{slug}/chapters/2").status_code == 200
        assert set(load_world(slug)[1].characters) == {"bryn"}

    @pytest.mark.asyncio
    async def test_only_versions_of_the_latest_chapter_can_be_used(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug)
        await write(slug, rewrite=1)
        assert client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 3}).status_code == 404
        await write(slug, choice_id="choice-1")
        assert client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1}).status_code == 409

    @pytest.mark.asyncio
    async def test_a_rewrite_after_going_back_gets_a_number_of_its_own(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First try.")
        await write(slug, "Second try.", rewrite=1)
        client.put(f"/api/worlds/{slug}/chapters/1/version", json={"version": 1})
        final, _ = await write(slug, "Third try.", rewrite=1)
        assert (final["chapter"]["version"], final["chapter"]["version_count"]) == (3, 3)

    @pytest.mark.asyncio
    async def test_deleting_a_chapter_deletes_every_version(self, client, stored_world):
        slug, base = stored_world[0].slug, stored_world[2]
        await write(slug)
        await write(slug, rewrite=1)
        assert len(list((base / "chapters").iterdir())) == 2
        assert client.delete(f"/api/worlds/{slug}/chapters/1").status_code == 200
        assert not list((base / "chapters").iterdir())

    @pytest.mark.asyncio
    async def test_a_change_goes_to_the_writer_with_the_chapter(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "First try.")
        _, asked = await write(slug, "Second try.", rewrite=1)
        assert asked["revision"] is None
        _, asked = await write(slug, "Third try.", rewrite=1, change=" Make it rain. ")
        assert asked["revision"] == ("# Second\n\nSecond try.", "Make it rain.", [])

    @pytest.mark.asyncio
    async def test_a_rewrite_is_told_what_was_corrected_about_people_who_are_new_in_the_chapter(self, client, stored_world):
        """Before the chapter there is nobody those corrections could be about."""
        slug = stored_world[0].slug
        await write(slug, "Bryn waits.", notes("Bryn"))
        client.put(f"/api/worlds/{slug}/characters/bryn", json={"name": "Brina", "description": "A smuggler"})
        _, asked = await write(slug, "Brina waits.", rewrite=1, change="Make it rain.")
        cfg, state, _ = load_world(slug)
        request = chapter_messages(cfg, WorldState(), "", revision=asked["revision"])[-1]["content"]
        assert "## What the reader has corrected since\n- Brina: A smuggler Looks: Bryn's looks" in request
        assert "- Brina, no longer Bryn\n" in request

    @pytest.mark.asyncio
    async def test_the_real_writer_can_rewrite_a_corrected_chapter(self, client, stored_world, monkeypatch):
        slug = stored_world[0].slug
        await write(slug, "Bryn waits.", notes("Bryn"))
        client.put(f"/api/worlds/{slug}/characters/bryn", json={"name": "Brina"})
        asked = []

        def generate(messages, *, schema=None, **options):
            asked.append(messages[-1]["content"])
            found = json.dumps({"summary": "It rains.", "choices": [{"text": "Stay"}, {"text": "Leave"}]})
            return TextGenerationResult(found if schema else "# Rain\n\nBrina waits in the rain.", "local", "mine", None)

        writer = MagicMock()
        writer.generate.side_effect = generate
        writer.context_for.return_value = 8192
        monkeypatch.setattr("living_storyworld.generator.get_text_provider", lambda *args, **options: writer)
        queue = asyncio.Queue()
        request = ChapterRewriteRequest(no_images=True, change="Make it rain.")
        await run_chapter_job(slug, request, queue, "job", None, settings=UserSettings(text_provider="local"), chapter_num=1)
        updates = [queue.get_nowait() for _ in range(queue.qsize())]
        assert updates[-1]["chapter"]["title"] == "Rain", updates[-1]
        assert "Make it rain." in asked[0] and "- Brina, no longer Bryn\n" in asked[0]


    @pytest.mark.asyncio
    async def test_a_rewrite_starts_with_the_corrections_to_who_was_there_before(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, "Bryn waits.", notes("Bryn"))
        await write(slug, "Bryn leaves.", notes("Bryn"), own_choice="Leave")
        client.put(f"/api/worlds/{slug}/characters/bryn", json={"description": "A smuggler"})
        told = []

        def look(base, cfg, state, **options):
            told.append(state.characters["bryn"].description)
            return DEFAULT

        with writing("Bryn stays.", notes("Bryn")) as writer:
            writer.side_effect = look
            request = ChapterRewriteRequest(no_images=True)
            await run_chapter_job(slug, request, asyncio.Queue(), "job", None, settings=UserSettings(), chapter_num=2)
        assert told == ["A smuggler"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("person, place", [("Tomas", "Port"), ("Anton", "Hill")])
    async def test_who_comes_back_in_the_next_chapter_has_their_corrections(self, client, stored_world, person, place):
        slug = stored_world[0].slug
        world, first = f"/api/worlds/{slug}", notes("Tomas")
        first.locations = [{"name": "Port"}]
        await write(slug, "Tomas waits.", first)
        client.put(f"{world}/characters/tomas", json={"name": "Anton", "description": "A baker"})
        client.put(f"{world}/locations/port", json={"name": "Hill", "description": "A cliff"})
        await write(slug, "Lea waits.", notes("Lea"), rewrite=1)
        again = notes(person)
        again.locations = [{"name": place, "description": "New"}]
        await write(slug, f"{person} arrives.", again, own_choice="Wait")

        def corrected():
            state = load_world(slug)[1]
            entries = [*state.characters.values(), *state.locations.values()]
            return [(entry.name, entry.description, entry.other_names) for entry in entries if entry.name != "Lea"]

        both = [("Anton", "A baker", ["Tomas"]), ("Hill", "A cliff", ["Port"])]
        assert corrected() == both and load_world(slug)[1].absent_characters == {}
        client.delete(f"{world}/chapters/2")
        assert corrected() == []
        assert client.put(f"{world}/chapters/1/version", json={"version": 1}).status_code == 200
        assert corrected() == both

    @pytest.mark.asyncio
    async def test_someone_new_does_not_get_the_corrections_of_a_namesake(self, client, stored_world):
        slug = stored_world[0].slug
        world = f"/api/worlds/{slug}"
        await write(slug, "Tomas waits.", notes("Tomas"))
        client.put(f"{world}/characters/tomas", json={"name": "Anton", "description": "A baker"})
        await write(slug, "Two wait.", notes("Captain Tomas", "Tomas Green"), rewrite=1)
        await write(slug, "A pilot arrives.", notes("Tomas Black"), own_choice="Wait")
        await write(slug, "Nobody comes.", notes("Lea"), rewrite=2)
        client.put(f"{world}/chapters/2/version", json={"version": 1})
        pilot = load_world(slug)[1].characters["tomas-black"]
        assert (pilot.name, pilot.description, pilot.other_names) == ("Tomas Black", None, [])
        client.delete(f"{world}/characters/tomas-black")
        client.delete(f"{world}/chapters/2")
        client.put(f"{world}/chapters/1/version", json={"version": 1})
        (anton,) = load_world(slug)[1].characters.values()
        assert (anton.name, anton.description) == ("Anton", "A baker")

    @pytest.mark.asyncio
    async def test_two_people_do_not_become_the_halves_of_an_older_join(self, client, stored_world):
        slug = stored_world[0].slug
        world = f"/api/worlds/{slug}"
        await write(slug, "Both wait.", notes("Mary", "Jane"))
        client.post(f"{world}/characters/mary/join", json={"into": "jane"})
        await write(slug, "Lea waits.", notes("Lea"), rewrite=1)
        await write(slug, "Two arrive.", notes("Mary Green", "Jane Doe"), own_choice="Wait")
        await write(slug, "Rob arrives.", notes("Rob"), rewrite=2)
        client.put(f"{world}/chapters/2/version", json={"version": 1})
        assert [person.name for person in load_world(slug)[1].characters.values()] == ["Lea", "Mary Green", "Jane Doe"]

    @pytest.mark.asyncio
    async def test_the_same_name_goes_before_a_similar_one(self, client, stored_world):
        slug = stored_world[0].slug
        world = f"/api/worlds/{slug}"
        await write(slug, "Jane waits.", notes("Jane"))
        client.put(f"{world}/characters/jane", json={"description": "A baker"})
        await write(slug, "Lea waits.", notes("Lea"), rewrite=1)
        await write(slug, "Jane Doe arrives.", notes("Jane Doe"), own_choice="Wait")
        client.put(f"{world}/characters/jane-doe", json={"name": "Nora"})
        await write(slug, "Jane arrives.", notes("Jane"), rewrite=2)
        _, jane = load_world(slug)[1].characters.values()
        assert (jane.name, jane.description) == ("Jane", "A baker")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("found", [("Tomas", "Captain Tomas"), ("Captain Tomas", "Tomas")])
    async def test_the_order_of_the_notes_makes_no_difference(self, client, stored_world, found):
        slug = stored_world[0].slug
        await write(slug, "Tomas waits.", notes("Captain Tomas"))
        client.put(f"/api/worlds/{slug}/characters/captain-tomas", json={"name": "Anton", "looks": "An eye patch"})
        await write(slug, "Lea waits.", notes("Lea"), rewrite=1)
        await write(slug, "Tomas arrives.", notes(*found), own_choice="Wait")
        _, anton = load_world(slug)[1].characters.values()
        assert (anton.name, anton.looks) == ("Anton", "An eye patch")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("found", [("Ada Stone", "Ben Stone"), ("Ben Stone", "Ada Stone")])
    @pytest.mark.parametrize("at_once", [True, False])
    async def test_someone_with_a_new_surname_is_not_taken_for_a_relative(self, client, stored_world, found, at_once):
        slug = stored_world[0].slug
        await write(slug, "Stone waits.", notes("Stone"))
        client.put(f"/api/worlds/{slug}/characters/stone", json={"name": "Ada Stone", "description": "A baker"})
        if not at_once:
            await write(slug, "Lea waits.", notes("Lea"), rewrite=1)
        await write(slug, "Ben arrives.", notes(*found), **({"rewrite": 1} if at_once else {"own_choice": "Wait"}))
        people = {person.name: person for person in load_world(slug)[1].characters.values()}
        assert people.keys() - {"Lea"} == {*found}
        assert (people["Ada Stone"].description, people["Ben Stone"].description) == ("A baker", None)
        assert people["Ben Stone"].looks == "Ben Stone's looks"

    @pytest.mark.asyncio
    async def test_corrections_are_gone_with_the_last_chapter_they_were_about(self, client, stored_world):
        slug = stored_world[0].slug
        chapters = f"/api/worlds/{slug}/chapters"
        await write(slug, "Tomas waits.", notes("Tomas"))
        await write(slug, "Lea arrives.", notes("Lea"), own_choice="Wait")
        client.put(f"/api/worlds/{slug}/characters/lea", json={"name": "Nora", "description": "A thief"})
        await write(slug, "Nobody comes.", notes("Tomas"), rewrite=2)
        assert list(load_world(slug)[1].absent_characters) == ["lea"]
        client.delete(f"{chapters}/2")
        assert load_world(slug)[1].absent_characters == {}
        await write(slug, "Lea rules.", notes("Lea"), rewrite=1)
        (lea,) = load_world(slug)[1].characters.values()
        assert (lea.name, lea.description) == ("Lea", None)
        # In a version that is left, they are needed.
        client.put(f"/api/worlds/{slug}/characters/lea", json={"name": "Queen Lea"})
        await write(slug, "Tomas rules.", notes("Tomas"), rewrite=1)
        await write(slug, "Olin arrives.", notes("Olin"), own_choice="Wait")
        client.delete(f"{chapters}/2")
        assert client.put(f"{chapters}/1/version", json={"version": 2}).status_code == 200
        assert [person.name for person in load_world(slug)[1].characters.values()] == ["Queen Lea"]


class TestWhatHappensNext:
    @pytest.mark.asyncio
    async def test_a_page_from_an_older_version_changes_nothing(self, client, stored_world):
        """Up to 3.1 it sent the number of chapters, or nothing."""
        slug = stored_world[0].slug
        await write(slug, "First try.")
        await write(slug, "Second try.", rewrite=1)
        before = load_world(slug)[1].to_dict()
        old_page, chapters = TestClient(app), f"/api/worlds/{slug}/chapters"
        for answer in (
            old_page.post(chapters, json={"after": 1, "choice_id": "choice-1"}),
            old_page.put(f"{chapters}/1/reroll", json={}),
            old_page.put(f"{chapters}/1/version", json={"version": 1}),
            old_page.delete(f"{chapters}/1"),
        ):
            assert answer.status_code == 409 and "Reload it" in answer.json()["detail"]
        assert load_world(slug)[1].to_dict() == before

    @pytest.mark.asyncio
    async def test_the_story_continues_with_the_choice_or_the_readers_own_words(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug)
        final, _ = await write(slug)
        assert final["error"] == "Choose what happens next before continuing the story."

        await write(slug, choice_id="choice-2")
        assert load_world(slug)[1].chapters[0].chosen.text == "Leave"
        await write(slug, own_choice="  Olin comes back.  ")
        first, second, _ = client.get(f"/api/worlds/{slug}").json()["chapters"]
        assert (first["selected_choice_id"], first["own_choice"]) == ("choice-2", None)
        assert (second["selected_choice_id"], second["own_choice"]) == (None, "Olin comes back.")

    @pytest.mark.asyncio
    async def test_an_earlier_answer_is_gone_with_the_chapter_it_led_to(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug)
        for answer in ({"own_choice": "Olin comes back."}, {"choice_id": "choice-2"}):
            await write(slug, **answer)
            assert client.delete(f"/api/worlds/{slug}/chapters/2").status_code == 200
            assert load_world(slug)[1].chapters[0].chosen is None
            final, _ = await write(slug)
            assert final["error"] == "Choose what happens next before continuing the story."
        cfg, state, dirs = load_world(slug)
        cfg.enable_choices = False
        save_world(slug, cfg, state, dirs)
        await write(slug)
        assert load_world(slug)[1].chapters[0].chosen is None

    @pytest.mark.asyncio
    async def test_only_the_latest_chapter_can_be_answered(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug, latest="")
        first = load_world(slug)[1].chapters[0].filename
        for latest in ("", "chapter-0002.md"):
            final, asked = await write(slug, choice_id="choice-1", latest=latest)
            assert (final["stage"], asked) == ("error", None) and "has changed since" in final["error"]
        assert load_world(slug)[1].chapters[0].chosen is None
        final, _ = await write(slug, choice_id="choice-1", latest=first)
        assert final["chapter"]["number"] == 2

    @pytest.mark.asyncio
    async def test_a_choice_counts_only_once_its_chapter_is_saved(self, client, stored_world):
        slug = stored_world[0].slug
        await write(slug)
        stop = StopSignal()
        stop.set()
        final, _ = await write(slug, choice_id="choice-1", stop=stop)
        assert final["stage"] == "stopped"
        assert load_world(slug)[1].chapters[0].chosen is None

    def test_worlds_from_before_version_2_still_open(self):
        chapter = Chapter.from_dict({"number": 1, "title": "One", "filename": "1.md", "choice_reasoning": "It fits."})
        assert chapter.chosen is None and chapter.version == 1


class TestStoppingEarly:
    @staticmethod
    async def stop_while_writing(slug, text, *, keep, during_notes=False):
        """Stop a job once the model has written text, or while it takes notes."""
        stop, queue, reads = StopSignal(), asyncio.Queue(), []

        def end():
            stop.keep = keep
            stop.set()

        def model(*args, on_text, **options):
            on_text(text)
            if not during_notes:
                end()
                on_text(text)
            return GeneratedChapterDraft(markdown=f"# Done\n\n{text}", title="Done")

        def read(cfg, state, markdown, *, settings, on_text):
            reads.append(markdown)
            if during_notes and len(reads) == 1:
                end()
                on_text("{")
            return notes("Bryn")

        with (
            patch("living_storyworld.chapter_jobs.write_chapter", side_effect=model),
            patch("living_storyworld.chapter_jobs.take_notes", side_effect=read),
        ):
            request = ChapterGenerateRequest(no_images=True)
            await run_chapter_job(slug, request, queue, "job", None, settings=UserSettings(), stop=stop)
        return [queue.get_nowait() for _ in range(queue.qsize())][-1]

    @pytest.mark.asyncio
    async def test_what_is_written_can_become_the_chapter(self, client, stored_world):
        slug = stored_world[0].slug
        text = '# The Gate\n\nBryn waited.\n\n"Who is it?" She lifted the'
        final = await self.stop_while_writing(slug, text, keep=True)
        assert final["stage"] == "complete"
        assert final["chapter"]["title"] == "The Gate"
        assert [choice["text"] for choice in final["chapter"]["choices"]] == ["Stay", "Leave"]
        content = client.get(f"/api/worlds/{slug}/chapters/1/content").json()["content"]
        assert content == '# The Gate\n\nBryn waited.\n\n"Who is it?"'

    @pytest.mark.asyncio
    @pytest.mark.parametrize("text", ["", "# Who Goes There?"])
    async def test_nothing_is_kept_before_the_chapter_has_begun(self, stored_world, text):
        slug = stored_world[0].slug
        final = await self.stop_while_writing(slug, text, keep=True)
        assert final["stage"] == "stopped"
        assert not load_world(slug)[1].chapters

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "text, kept",
        [
            ("Bryn lifted the", "Bryn lifted the"),
            # "It rained. 'Is it her?' Bryn" and "It rained. Bryn" in Japanese
            ("\u96e8\u3060\u3002\u300c\u5f7c\u5973\uff1f\u300d\u30d6\u30ea\u30f3", "\u96e8\u3060\u3002\u300c\u5f7c\u5973\uff1f\u300d"),
            ("\u96e8\u3060\u3002\u30d6\u30ea\u30f3", "\u96e8\u3060\u3002"),
            ("It cost 3.50 at", "It cost 3.50 at"),
        ],
    )
    async def test_the_reader_keeps_whole_sentences_or_all_of_it(self, client, stored_world, text, kept):
        slug = stored_world[0].slug
        final = await self.stop_while_writing(slug, f"# The Gate\n\n{text}", keep=True)
        assert final["stage"] == "complete"
        assert client.get(f"/api/worlds/{slug}/chapters/1/content").json()["content"] == f"# The Gate\n\n{kept}"

    @pytest.mark.asyncio
    async def test_a_finished_chapter_still_gets_its_notes(self, stored_world):
        slug = stored_world[0].slug
        final = await self.stop_while_writing(slug, "Bryn waited.", keep=True, during_notes=True)
        assert final["stage"] == "complete" and "warning" not in final["chapter"]
        assert final["chapter"]["summary"] == "About Bryn"

    @pytest.mark.asyncio
    async def test_the_stop_request_says_whether_to_keep_it(self, client, stored_world):
        from living_storyworld.api import chapters
        from living_storyworld.api.chapter_progress import ChapterProgress

        slug = stored_world[0].slug
        job = chapters.active_jobs["job"] = ChapterProgress(slug, "job")
        url = f"/api/worlds/{slug}/chapters/jobs/job/stop"
        assert client.post(url, json={"keep": True}).status_code == 200
        assert job.stop.is_set() and job.stop.keep
        assert client.post(url).status_code == 200
        assert not job.stop.keep
