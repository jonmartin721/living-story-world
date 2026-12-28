"""Correcting what the story remembers, now and wherever it is stored."""

from functools import partial
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from living_storyworld.api.world_operations import world_operation
from living_storyworld.corrections import NameTakenError, bring_back, correct, forget, join, keep_corrections
from living_storyworld.memory import people_in, people_of, remember, story_so_far
from living_storyworld.models import Chapter, ChapterNotes, ChapterVersion, Character, Location, WorldConfig, WorldState
from living_storyworld.prompts import Revision, chapter_messages, plan_messages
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


def after(number, *people, cast=None, places=()):
    """A version of a chapter that is not in use, and who was there after it."""
    names = [item.name for item in people] if cast is None else cast
    return ChapterVersion(chapter(number, *names), entities(*people, places=places))


def names(state):
    return [item.name for item in state.characters.values()]


class TestCorrect:
    def test_changes_only_what_is_given(self):
        state = story(person("Tomas", description="A ghost", looks="see-through"))
        correct(state, "characters", "tomas", {"name": "Tomas", "description": None})
        tomas = state.characters["tomas"]
        assert (tomas.description, tomas.looks, tomas.corrected, tomas.other_names) == (None, "see-through", ["description"], [])

    def test_another_spelling_is_still_found_in_older_text(self):
        state = story(person("Hélène", looks="tall"), chapters=[chapter(1, "Hélène", image_prompt="Hélène waves.")])
        correct(state, "characters", "hélène", {"name": "HÉLÈNE"})
        helene = state.characters["hélène"]
        assert helene.other_names == ["Hélène"]
        assert people_in("Hélène waves.", state) == people_in("HÉLÈNE waves.", state) == [helene]

    def test_someone_who_is_only_in_another_version_keeps_their_old_name(self):
        anton = person("Anton", other_names=["Tomas"], corrected=["name"])
        state = story(person("Lea"), chapters=[chapter(1, "Lea", versions=[after(2, person("Tomas"))])])
        state.absent_characters["tomas"] = anton
        with pytest.raises(NameTakenError, match="Earlier chapters call Anton Tomas."):
            correct(state, "characters", "lea", {"name": "Tomas"})
        correct(state, "characters", "lea", {"name": "Anton"})
        assert names(state) == ["Anton"]

    def test_a_short_name_stays_with_who_it_was_about(self):
        """Since Mary Jane is in the story, it's unclear who Jane is."""
        jane, mary = person("Jane Doe"), person("Mary Jane")
        chapters = [chapter(1, "Jane"), chapter(2, "Mary Jane", before=entities(jane))]
        state = story(jane, mary, chapters=chapters)
        correct(state, "characters", "jane-doe", {"name": "June"})
        assert [[item.name for item in people_of(one, state)] for one in state.chapters] == [["June"], ["Mary Jane"]]

    def test_a_name_from_earlier_chapters_stays_with_its_owner(self):
        """Those chapters and their pictures would be about both."""
        state = story(person("Ines"), person("Tomas"), chapters=[chapter(1, "Ines", "Tomas")])
        correct(state, "characters", "tomas", {"name": "Anton"})
        with pytest.raises(NameTakenError, match="Earlier chapters call Anton Tomas. Choose another name."):
            correct(state, "characters", "ines", {"name": "Tomas"})
        assert names(state) == ["Ines", "Anton"]
        correct(state, "characters", "tomas", {"name": "Tomas"})
        assert state.characters["tomas"].other_names == []

    def test_a_new_name_leaves_what_is_written_alone(self):
        state = story(
            person("Tomas Vale", looks="tall"),
            person("Ines", description="Tomas's sister"),
            chapters=[chapter(1, "Tomas", "Ines", summary="Tomas meets Ines.", image_prompt="Tomas waves.")],
        )
        correct(state, "characters", "tomas-vale", {"name": "Anton"})
        anton, first = state.characters["tomas-vale"], state.chapters[0]
        assert (anton.name, anton.other_names) == ("Anton", ["Tomas Vale"])
        assert (first.summary, state.characters["ines"].description) == ("Tomas meets Ines.", "Tomas's sister")
        assert people_of(first, state) == [anton, state.characters["ines"]]
        # A picture of what is already written still gets their looks.
        assert people_in(first.image_prompt, state) == people_in("Anton waves.", state) == [anton]

    def test_the_next_chapter_is_told_both_names(self, tmp_path):
        mill = Location(id="mill", name="The Mill")
        state = story(person("Tomas"), places=[mill], chapters=[chapter(1, "Tomas")])
        correct(state, "characters", "tomas", {"name": "Anton"})
        correct(state, "locations", "mill", {"name": "The Forge"})
        told = story_so_far(state, tmp_path, "", 10_000)
        assert "- Anton (called Tomas in earlier chapters): " in told
        assert "- The Forge (called The Mill in earlier chapters): " in told
        for ask in (plan_messages, chapter_messages, partial(chapter_messages, revision=Revision("Tomas waits.", "Rain."))):
            request = ask(WorldConfig(title="Harbor", slug="harbor", theme="Ships"), state, told)[-1]["content"]
            assert "- Anton, no longer Tomas\n- The Forge, no longer The Mill\n" in request
        remember(state, ChapterNotes(characters=[{"name": "Tomas"}], locations=[{"name": "Mill"}]), 2)
        assert names(state) == ["Anton"] and list(state.locations) == ["mill"]

    def test_only_names_that_were_used_are_remembered(self):
        state = story(person("Tomas"), chapters=[chapter(1, "Tomas", before=entities())])
        for name, others in (("Antno", ["Tomas"]), ("Anton", ["Tomas"]), ("Tomas", []), ("Anton", ["Tomas"])):
            correct(state, "characters", "tomas", {"name": name})
            assert (state.characters["tomas"].name, state.characters["tomas"].other_names) == (name, others)
        state.chapters.append(chapter(2, before=state.entities()))
        correct(state, "characters", "tomas", {"name": "Milo"})
        assert state.characters["tomas"].other_names == ["Tomas", "Anton"]
        state.characters["ines"] = person("Ines")
        join(state, "characters", "tomas", "ines")
        assert state.characters["ines"].other_names == ["Tomas", "Anton"]

    def test_nobody_else_drops_out_of_a_chapter(self):
        tom, boy = person("Tom Hale"), person("The Boy")
        state = story(tom, boy, chapters=[chapter(1, "Tom", "The Boy", versions=[after(1, tom, boy, cast=["Tom"])])])
        correct(state, "characters", "the-boy", {"name": "Tom Reed"})
        assert [item.name for item in people_of(state.chapters[0], state)] == ["Tom Hale", "Tom Reed"]
        use_version(state, 1)
        assert [item.name for item in people_of(state.chapters[0], state)] == ["Tom Hale"]

    def test_a_taken_name_is_refused(self):
        state = story(person("Ines"), person("The Baker"))
        before = state.to_dict()
        with pytest.raises(NameTakenError, match="Ines already exists"):
            correct(state, "characters", "the-baker", {"name": "ines"})
        assert state.to_dict() == before

    @pytest.mark.parametrize("kind", ["characters", "locations"])
    def test_a_name_is_refused_if_another_version_would_have_it_twice(self, kind):
        def cards(*names):
            made = [person(name) if kind == "characters" else Location(id=name.lower(), name=name) for name in names]
            return WorldState(**{kind: {card.id: card for card in made}})

        state = cards("Nora", "Olin")
        state.chapters.append(chapter(1, versions=[ChapterVersion(chapter(1), cards("Nora", "Ada").entities())]))
        before = state.to_dict()
        with pytest.raises(NameTakenError, match="Another version of chapter 1 has both Nora and Ada. Choose another name."):
            correct(state, kind, "nora", {"name": "Ada"})
        assert state.to_dict() == before
        # Olin isn't in the other version. Once he and Nora are one, he would be.
        correct(state, kind, "olin", {"name": "Ada"})
        before = state.to_dict()
        with pytest.raises(NameTakenError, match="has both Nora and Ada"):
            join(state, kind, "nora", "olin")
        assert state.to_dict() == before

    def test_a_name_is_refused_if_somebody_has_it_since_another_version(self):
        """Tomas is only Tomas in the one with both. The reader has called him Anton in another."""
        both = ChapterVersion(chapter(1, "Tomas", "Ines"), entities(person("Tomas"), person("Ines")))
        state = story(person("Ines"), chapters=[chapter(1, "Ines", versions=[both])])
        anton = person("Anton", other_names=["Tomas"], noted_as=["Tomas"], corrected=["name"])
        state.absent_characters["tomas"] = anton
        with pytest.raises(NameTakenError, match="Another version of chapter 1 has both Ines and Anton."):
            correct(state, "characters", "ines", {"name": "Anton"})

    @pytest.mark.parametrize("other", ["tomas", "Thomas"])
    def test_a_name_that_is_nowhere_in_the_story_is_forgotten(self, other):
        state = story(person("Tomas"), chapters=[chapter(1, "Tomas")])
        correct(state, "characters", "tomas", {"name": other})
        assert state.characters["tomas"].other_names == ["Tomas"]
        correct(state, "characters", "tomas", {"name": "Tomas"})
        assert state.characters["tomas"].other_names == []

    def test_someone_without_a_name_can_get_one(self):
        state = story(Character(id="x", name=""), chapters=[chapter(1)])
        correct(state, "characters", "x", {"name": "Mara"})
        assert (state.characters["x"].name, state.characters["x"].other_names) == ("Mara", [])

    def test_the_next_chapter_does_not_bring_a_mistake_back(self):
        state = story(person("Tomas", description="A ghost", looks="see-through", status="hurt", last_seen=1))
        correct(state, "characters", "tomas", {"description": None, "looks": None, "status": "well"})
        noted = {"name": "Tomas", "description": "A ghost", "looks": "pale", "status": ""}
        remember(state, ChapterNotes(characters=[noted]), 2)
        tomas = state.characters["tomas"]
        assert (tomas.description, tomas.looks, tomas.status) == (None, None, "well")
        remember(state, ChapterNotes(characters=[{**noted, "status": "at sea"}]), 3)
        assert (tomas.status, tomas.corrected) == ("at sea", ["description", "looks"])


class TestJoin:
    def test_the_second_keeps_its_details_and_gets_what_it_has_none_of(self):
        baker = person("The Baker", description="Sells bread", looks="floury", portrait="b.png", status="asleep", last_seen=3)
        ines = person("Ines", description="Tomas's sister", status="awake", last_seen=2)
        state = story(ines, baker, chapters=[chapter(1, "The Baker", "Ines", summary="The Baker opens.")])
        join(state, "characters", "the-baker", "ines")
        assert list(state.characters) == ["ines"]
        one = state.characters["ines"]
        assert (one.name, one.other_names, one.description) == ("Ines", ["The Baker"], "Tomas's sister")
        assert (one.looks, one.portrait, one.status, one.last_seen) == ("floury", "b.png", "asleep", 3)
        assert people_of(state.chapters[0], state) == [one]

    def test_a_portrait_has_to_match_the_looks(self):
        state = story(person("Ines", looks="tall"), person("Baker", looks="floury", portrait="b.png"))
        join(state, "characters", "baker", "ines")
        assert (state.characters["ines"].looks, state.characters["ines"].portrait) == ("tall", None)

    @pytest.mark.parametrize(
        "last_seen, status, expected",
        [(2, "asleep", ("awake", 3)), (4, "asleep", ("asleep", 4)), (4, None, ("awake", 4)), (None, "asleep", ("awake", 3))],
    )
    def test_the_latest_status_stays(self, last_seen, status, expected):
        state = story(person("Ines", status="awake", last_seen=3), person("Baker", status=status, last_seen=last_seen))
        correct(state, "characters", "ines", {"status": "awake at last"})
        join(state, "characters", "baker", "ines")
        ines = state.characters["ines"]
        assert (ines.status.removesuffix(" at last"), ines.last_seen) == expected
        assert ("status" in ines.corrected) == (expected[0] == "awake")

    def test_someone_stays_in_a_chapter_that_has_only_half_of_their_name(self):
        state = story(person("Mary Jane"), person("Jane"), chapters=[chapter(1, "Mary")])
        join(state, "characters", "jane", "mary-jane")
        assert people_of(state.chapters[0], state) == [state.characters["mary-jane"]]

    def test_what_was_emptied_stays_empty(self):
        state = story(person("Ava", description="A ghost"), person("Bea"), chapters=[chapter(1, "Ava", "Bea")])
        correct(state, "characters", "ava", {"description": None})
        join(state, "characters", "ava", "bea")
        remember(state, ChapterNotes(characters=[{"name": "Ava", "description": "A ghost"}]), 2)
        assert state.characters["bea"].description is None

    def test_places_can_be_joined(self):
        state = story(places=[Location(id="mill", name="The Mill"), Location(id="old", name="Ruin", description="Burnt")])
        join(state, "locations", "old", "mill")
        assert list(state.locations) == ["mill"]
        assert (state.locations["mill"].description, state.locations["mill"].other_names) == ("Burnt", ["Ruin"])
        correct(state, "locations", "mill", {"name": "The Forge"})
        assert state.locations["mill"].other_names == ["Ruin", "The Mill"]


class TestForget:
    def test_someone_is_gone_from_the_chapters_and_every_copy(self):
        ghost, ines = person("The Ghost"), person("Ines")
        state = story(
            ghost,
            ines,
            person("Ghost Hunter"),
            chapters=[
                chapter(1, "The Ghost", "Ines", "A crowd"),
                chapter(2, before=entities(ghost), versions=[after(2, ghost, ines, cast=["Ghost", "Ines"])]),
            ],
        )
        forget(state, "characters", "the-ghost")
        assert names(state) == ["Ines", "Ghost Hunter"]
        first, second = state.chapters
        assert first.characters_in_scene == ["Ines", "A crowd"]
        assert second.entity_context["characters"] == {}
        assert list(second.other_versions[0].after["characters"]) == ["ines"]
        assert second.other_versions[0].chapter.characters_in_scene == ["Ines"]

    def test_the_copies_have_someone_under_every_name(self):
        baker, ines = person("The Baker"), person("Ines")
        state = story(ines, baker, chapters=[chapter(1, before=entities()), chapter(2, before=entities(ines, baker))])
        join(state, "characters", "the-baker", "ines")
        correct(state, "characters", "ines", {"name": "Mara"})
        forget(state, "characters", "ines")
        assert state.chapters[1].entity_context["characters"] == {}

    def test_a_short_name_does_not_become_somebody_new(self):
        state = story(person("Tom Hale"), chapters=[chapter(1, "Tom")])
        forget(state, "characters", "tom-hale")
        assert state.chapters[0].characters_in_scene == []

    def test_someone_with_a_similar_name_in_another_version_stays(self):
        captain, other = person("Captain Tomas"), after(1, person("Tomas"))
        state = story(captain, chapters=[chapter(1, "Captain Tomas", versions=[other])])
        forget(state, "characters", "captain-tomas")
        use_version(state, 1)
        assert names(state) == state.chapters[0].characters_in_scene == ["Tomas"]

    def test_a_short_name_is_not_about_somebody_else_then(self):
        ada, ben = person("Ada Stone"), person("Ben Stone")
        chapters = [chapter(1, "Stone", "Ben Stone", versions=[after(1, ada, ben, cast=["Stone", "Ada Stone"])])]
        state = story(ada, ben, chapters=chapters)
        forget(state, "characters", "ada-stone")
        assert state.chapters[0].characters_in_scene == ["Ben Stone"]
        assert state.chapters[0].other_versions[0].chapter.characters_in_scene == []

    @pytest.mark.parametrize("captain, into", [(False, None), (True, "mary-jane"), (True, "the-captain")])
    def test_a_short_name_from_before_they_were_in_the_story_stays(self, captain, into):
        """The first chapter is from an older version, which didn't store who was there."""
        jane, mary = person("Jane Doe"), person("Mary Jane")
        earlier = [person("The Captain")] if captain else []
        chapters = [
            chapter(1, "Jane"),
            chapter(2, "Jane"),
            chapter(3, "Mary Jane", before=entities(jane, *earlier)),
            chapter(4, "Mary Jane", before=entities(jane, *earlier, mary)),
        ]
        state = story(jane, *earlier, mary, chapters=chapters)
        if into:
            join(state, "characters", "mary-jane" if into == "the-captain" else "the-captain", into)
        forget(state, "characters", into or "mary-jane")
        assert [[item.name for item in people_of(one, state)] for one in state.chapters] == [["Jane Doe"], ["Jane Doe"], [], []]

    def test_nobody_else_leaves_an_earlier_cast(self):
        """Mary was taken for Mary Green in the first chapter, and has a card of her own since the second."""
        green, mary, lea = person("Mary Green"), person("Mary"), person("Lea")
        chapters = [chapter(1, "Mary Green", "Mary", "Lea"), chapter(2, "Mary", before=entities(green, lea))]
        for change in (
            lambda state: forget(state, "characters", "mary-green"),
            lambda state: correct(state, "characters", "mary-green", {"name": "Nora"}),
            lambda state: join(state, "characters", "lea", "mary-green"),
        ):
            state = story(green, lea, mary, chapters=chapters)
            change(state)
            assert "Mary" in [item.name for item in people_of(state.chapters[0], state)]

    def test_a_short_name_goes_with_who_it_was_about(self):
        """Nobody can tell anymore from the people there are now."""
        ada, ben, cal = (person(f"{name} Stone") for name in ("Ada", "Ben", "Cal"))
        chapters = [chapter(1, "Ada Stone"), chapter(2, "Stone", before=entities(ada)), chapter(3, "Ben Stone", before=entities(ada))]
        state = story(ada, ben, cal, chapters=[*chapters, chapter(4, "Cal Stone", before=entities(ada, ben))])
        forget(state, "characters", "ada-stone")
        forget(state, "characters", "ben-stone")
        assert [item.characters_in_scene for item in state.chapters] == [[], [], [], ["Cal Stone"]]

    def test_a_relative_in_another_version_stays_whatever_the_new_name_is(self):
        ben = after(1, person("Ben Stone", portrait="ben.png"))
        chapters = [chapter(1, "Stone", versions=[ben]), chapter(2, "Ada Stone", before=entities(person("Stone")))]
        state = story(person("Stone"), chapters=chapters)
        correct(state, "characters", "stone", {"name": "Ada"})
        forget(state, "characters", "stone")
        assert [chapter.characters_in_scene for chapter in state.chapters] == [[], []]
        (version,) = state.chapters[0].other_versions
        assert list(version.after["characters"]) == ["ben-stone"] and version.chapter.characters_in_scene == ["Ben Stone"]

    def test_two_people_in_another_version_are_not_both_taken_for_someone(self):
        two = after(1, person("Tomas Green"), person("Captain Tomas"))
        state = story(person("Tomas"), chapters=[chapter(1, "Tomas", versions=[two])])
        correct(state, "characters", "tomas", {"looks": "tall"})
        earlier = WorldState.from_dict(two.after)
        keep_corrections(earlier, state, 1)
        assert [item.looks for item in earlier.characters.values()] == [None, None]
        forget(state, "characters", "tomas")
        (version,) = state.chapters[0].other_versions
        assert list(version.after["characters"]) == ["tomas-green", "captain-tomas"]
        assert version.chapter.characters_in_scene == ["Tomas Green", "Captain Tomas"]

    def test_someone_who_could_be_two_people_now_stays(self):
        """Ids only have the letters a to z, so the first of the two has the id that was taken before."""
        one, *two = "\u674e", "\u674e \u660e", "\u674e \u534e"
        apart = after(1, Character(id="world", name=one))
        people = [Character(id=id, name=name) for id, name in zip(("world", "world-2"), two)]
        state = story(*people, chapters=[chapter(1, *two, versions=[apart])])
        forget(state, "characters", "world")
        (version,) = state.chapters[0].other_versions
        assert [item["name"] for item in version.after["characters"].values()] == [one]
        assert version.chapter.characters_in_scene == [one]

    @pytest.mark.parametrize("name", ["Lea", "Mira"])
    def test_both_of_two_joined_people_are_found_in_another_version(self, name):
        apart = after(1, person("Tomas"), person("Lea"), person("Nora", description="A cook"))

        def joined():
            state = story(person("Tomas"), person("Lea"), chapters=[chapter(1, "Tomas", "Lea", versions=[apart])])
            join(state, "characters", "tomas", "lea")
            correct(state, "characters", "lea", {"name": name})
            return state

        state = joined()
        use_version(state, 1)
        assert [(item.name, item.description) for item in state.characters.values()] == [(name, None), ("Nora", "A cook")]
        state = joined()
        forget(state, "characters", "lea")
        use_version(state, 1)
        assert names(state) == state.chapters[0].characters_in_scene == ["Nora"]

    @pytest.mark.parametrize("key, into", [("mary", "jane"), ("jane", "mary")])
    def test_someone_who_could_be_both_halves_of_a_join_stays(self, key, into):
        others = after(1, person("Mary Jane"), person("Mary Green"))
        state = story(person("Mary"), person("Jane"), chapters=[chapter(1, "Mary", "Jane", versions=[others])])
        join(state, "characters", key, into)
        earlier = WorldState.from_dict(others.after)
        keep_corrections(earlier, state, 1)
        assert names(earlier) == ["Mary Jane", "Mary Green"]
        forget(state, "characters", into)
        (version,) = state.chapters[0].other_versions
        assert names(WorldState.from_dict(version.after)) == ["Mary Jane", "Mary Green"]
        assert version.chapter.characters_in_scene == ["Mary Jane", "Mary Green"]

    def test_someone_with_the_first_name_of_somebody_who_was_joined_stays(self):
        others = after(1, person("Tomas Black"), person("Tomas Green"))
        state = story(person("Tomas"), person("The Pilot"), chapters=[chapter(1, "Tomas", "The Pilot", versions=[others])])
        join(state, "characters", "the-pilot", "tomas")
        correct(state, "characters", "tomas", {"name": "Tomas Black"})
        earlier = WorldState.from_dict(others.after)
        keep_corrections(earlier, state, 1)
        assert names(earlier) == ["Tomas Black", "Tomas Green"]
        forget(state, "characters", "tomas")
        (version,) = state.chapters[0].other_versions
        assert names(WorldState.from_dict(version.after)) == ["Tomas Black", "Tomas Green"]

    def test_two_people_are_not_both_taken_for_one_half_of_a_join(self):
        two = after(1, person("Tomas Green"), person("Captain Tomas"))
        state = story(person("Tomas"), person("Lea"), chapters=[chapter(1, "Tomas", "Lea", versions=[two])])
        join(state, "characters", "tomas", "lea")
        forget(state, "characters", "lea")
        use_version(state, 1)
        assert names(state) == ["Tomas Green", "Captain Tomas"]

    def test_someone_who_was_set_aside_with_only_the_first_name_stays(self):
        pilot = person("Tomas Black")
        state = story(pilot, chapters=[chapter(1, "Tomas Black", versions=[after(1, person("Tomas"))])])
        state.absent_characters["tomas"] = person("Tomas", description="A baker", corrected=["description"])
        forget(state, "characters", "tomas-black")
        use_version(state, 1)
        assert [(item.name, item.description) for item in state.characters.values()] == [("Tomas", "A baker")]
        assert state.chapters[0].characters_in_scene == ["Tomas"]

    def test_an_entry_without_a_name_can_be_forgotten(self):
        nobody = Character(id="x", name="")
        state = story(nobody, chapters=[chapter(1, before=entities(nobody))])
        forget(state, "characters", "x")
        assert not state.characters and not state.chapters[0].entity_context["characters"]

    def test_someone_else_with_the_id_in_another_version_is_left_alone(self):
        other = Character(id="tomas", name="Olin", description="A sailor")
        state = story(person("Tomas", description="A baker"), chapters=[chapter(1, "Tomas", versions=[after(1, other)])])
        forget(state, "characters", "tomas")
        assert not state.characters and state.chapters[0].other_versions[0].after == entities(other)

    def test_one_of_two_people_with_the_same_name_stays(self):
        """Models used to choose the ids, so older worlds can have both."""
        guards = [Character(id="guard", name="Guard"), Character(id="gate-guard", name="The Guard")]
        state = story(*guards, chapters=[chapter(1, before=entities(*guards))])
        forget(state, "characters", "guard")
        assert list(state.characters) == list(state.chapters[0].entity_context["characters"]) == ["gate-guard"]


class TestKeep:
    """What is left of the corrections in people and places as they were at another time."""

    def test_they_reach_someone_who_was_described_differently(self):
        state = story(
            person("Tomas", description="Ines's son", looks="a boy", last_seen=1),
            places=[Location(id="mill", name="The Mill")],
            chapters=[
                chapter(1, "Tomas", versions=[after(1, person("Tomas", description="A child"), places=[Location("mill", "Mill")])])
            ],
        )
        correct(state, "characters", "tomas", {"name": "Anton", "description": "Ines's brother", "looks": "a man"})
        correct(state, "locations", "mill", {"description": "Burnt down"})
        use_version(state, 1)
        anton = state.characters["tomas"]
        assert (anton.name, anton.description, anton.looks) == ("Anton", "Ines's brother", "a man")
        assert people_of(state.chapters[0], state) == [anton]
        assert state.locations["mill"].description == "Burnt down"
        # They count as corrections there too.
        assert set(anton.corrected) == {"name", "description", "looks"}

    def test_they_reach_someone_new_with_an_old_name(self):
        """As after a rewrite of the chapter they first appeared in."""
        now = story(person("Tomas", description="Ines's son"), chapters=[chapter(1, "Tomas")])
        correct(now, "characters", "tomas", {"name": "Anton", "description": None})
        rewritten = story(person("Tomas", description="Ines's nephew"), person("Captain Tomas", description="A sailor"))
        keep_corrections(rewritten, now, 1)
        anton, captain = rewritten.characters.values()
        assert (anton.name, anton.description, anton.other_names) == ("Anton", None, ["Tomas"])
        assert set(anton.corrected) == {"name", "description"}
        assert (captain.name, captain.description, captain.corrected) == ("Captain Tomas", "A sailor", [])

    def test_a_first_name_that_two_people_have_is_neither(self):
        both, one = after(1, person("Tomas Green"), person("Tomas Black")), after(1, person("Tomas"))
        one.chapter.version = 2
        state = story(person("Tomas Black"), chapters=[chapter(1, "Tomas Black", versions=[both, one], version=3)])
        correct(state, "characters", "tomas-black", {"name": "Pavel", "description": "A pilot"})
        use_version(state, 2)
        assert [(item.name, item.description) for item in state.characters.values()] == [("Tomas", None)]
        use_version(state, 1)
        assert [(item.name, item.other_names) for item in state.characters.values()] == [
            ("Tomas Green", []),
            ("Pavel", ["Tomas Black"]),
        ]

    def test_a_fuller_name_in_a_chapter_tells_relatives_apart(self):
        cast = ("Stone", "Ada Stone", "Lea")
        state = story(person("Stone"), person("Lea"), chapters=[chapter(1, *cast, versions=[after(1, person("Ben Stone"))])])
        correct(state, "characters", "stone", {"looks": "tall"})
        correct(state, "characters", "lea", {"name": "Nora"})
        use_version(state, 1)
        assert [(item.name, item.looks) for item in state.characters.values()] == [("Ben Stone", None)]

    def test_a_place_with_a_similar_name_is_another_one(self):
        now = story(places=[Location(id="mill", name="Mill")])
        correct(now, "locations", "mill", {"description": "Burnt"})
        earlier = story(places=[Location(id="old-mill", name="Old Mill")])
        keep_corrections(earlier, now, 1)
        assert earlier.locations["old-mill"].description is None

    def test_a_portrait_is_the_latest_one_there_is(self):
        def faces(looks, portrait, previous):
            return story(person("Tomas", looks=looks, portrait=portrait, previous_portrait=previous, previous_looks=previous))

        def face(state):
            tomas = state.characters["tomas"]
            return tomas.looks, tomas.portrait, tomas.previous_portrait, tomas.previous_looks

        earlier = faces("old", "1.png", None)
        keep_corrections(earlier, faces(None, None, None), 1)
        assert face(earlier) == ("old", "1.png", None, None)
        keep_corrections(earlier, faces("new", "2.png", "1.png"), 1)
        assert face(earlier) == ("new", "2.png", "1.png", "1.png")

    def test_what_was_joined_stays_one(self):
        baker = person("The Baker", description="Sells bread", portrait="b.png", status="asleep", last_seen=1)
        ines = person("Ines", looks="tall")
        now = story(baker, ines, chapters=[chapter(1, "The Baker", "Ines")])
        join(now, "characters", "the-baker", "ines")
        earlier = story(baker, person("Old Baker"), person("Ines", description="A stranger"))
        for _ in range(2):
            keep_corrections(earlier, now, 2)
            assert list(earlier.characters) == ["old-baker", "ines"]
            one = earlier.characters["ines"]
            assert (one.description, one.looks, one.status, one.portrait) == ("Sells bread", "tall", "asleep", None)
            # It is as good as the one it is from.
            assert (one.other_names, one.joined) == (["The Baker"], True)
            now = earlier
            earlier = story(baker, person("Old Baker"), person("Ines"))

    def test_a_status_belongs_to_the_chapter_it_is_from(self):
        def tomas(last_seen, status="hurt"):
            return story(person("Tomas", status=status, last_seen=last_seen))

        now = tomas(2)
        correct(now, "characters", "tomas", {"status": "well"})
        for last_seen, chapter_number, expected in ((2, 3, "well"), (1, 3, "hurt"), (2, 2, "hurt")):
            earlier = tomas(last_seen)
            keep_corrections(earlier, now, chapter_number)
            person_then = earlier.characters["tomas"]
            assert person_then.status == expected
            assert person_then.corrected == (["status"] if expected == "well" else [])

    def test_two_people_do_not_become_one_or_get_the_same_name(self):
        now = story(person("Tomas"), chapters=[chapter(1, "Tomas")])
        correct(now, "characters", "tomas", {"name": "Anton", "description": "A baker"})
        earlier = story(person("Anton", description="A sailor"), person("Tomas", description="A smith"))
        keep_corrections(earlier, now, 1)
        assert [(item.name, item.description, item.other_names) for item in earlier.characters.values()] == [
            ("Anton", "A sailor", []),
            ("Tomas", "A baker", []),
        ]

    def test_someone_with_a_similar_name_is_not_taken_for_them(self):
        now = story(person("Bryn", description="A pilot"))
        correct(now, "characters", "bryn", {"description": "A smuggler"})
        earlier = story(person("Captain Bryn", description="Her uncle"), person("Bryn", description="A pilot"))
        keep_corrections(earlier, now, 1)
        assert [item.description for item in earlier.characters.values()] == ["Her uncle", "A smuggler"]


    @pytest.mark.parametrize("cast", [("Nora", "Ada"), ("Ada", "Nora")])
    def test_somebody_else_keeps_their_name(self, cast):
        """A rename like this is refused now."""
        now = story(person("Nora", noted_as=["Nora"], corrected=["name"]), person("Ada", description="A pilot"))
        now.characters["nora"].name = "Ada"
        now.absent_characters["ada"] = now.characters.pop("ada")
        now.absent_characters["ada"].corrected = ["description"]
        earlier = story(*map(person, cast))
        keep_corrections(earlier, now, 1)
        assert [(item.name, item.description) for item in earlier.characters.values()] == [
            (name, "A pilot" if name == "Ada" else None) for name in cast
        ]

    @pytest.mark.parametrize("kind", ["characters", "locations"])
    @pytest.mark.parametrize("found", [("Mira", "Ava"), ("Ava", "Mira")])
    def test_a_name_from_two_versions_is_only_for_one_of_them(self, kind, found):
        """The reader has called both Bea, each in a version without the other."""
        make = person if kind == "characters" else lambda name, **details: Location(id=name.lower(), name=name, **details)
        mira, ava = (make("Bea", other_names=[name], noted_as=[name], corrected=["name"]) for name in ("Mira", "Ava"))
        now = WorldState(**{kind: {"ava": ava}, f"absent_{kind}": {"mira-2": mira}})
        rewritten = WorldState()
        keep_corrections(rewritten, now, 1)
        notes = ChapterNotes(**{kind: [{"name": name} for name in found]})
        bring_back(rewritten, notes, 1)
        remember(rewritten, notes, 1)
        keep_corrections(rewritten, now, 1)
        assert [item.name for item in getattr(rewritten, kind).values()] == ["Bea", found[1]]

    @pytest.mark.parametrize("kind", ["characters", "locations"])
    def test_who_was_joined_keeps_their_details_on_every_way_back(self, kind):
        make = person if kind == "characters" else lambda name, **details: Location(id=name.lower(), name=name, **details)
        both = {"baker": make("The Baker", description="A baker"), "ines": make("Ines", description="A sailor")}
        chapters = [chapter(1, versions=[ChapterVersion(chapter(1), WorldState(**{kind: both}).entities())])]
        state = WorldState(**{kind: {**both, "lea": make("Lea")}}, chapters=chapters)
        state.chapters[0].version = 3
        join(state, kind, "baker", "ines")
        getattr(state, kind)["ines"].corrected.remove("description")
        # By way of a version that has neither of them
        elsewhere = WorldState(**{kind: {"lea": make("Lea")}}, chapters=state.chapters)
        keep_corrections(elsewhere, state, 1)
        use_version(elsewhere, 1)
        assert [(key, item.name, item.description) for key, item in getattr(elsewhere, kind).items()] == [("ines", "Ines", "A sailor")]

    @pytest.mark.parametrize("kind", ["characters", "locations"])
    def test_a_name_that_is_free_again_leads_to_who_had_it(self, kind):
        make = person if kind == "characters" else lambda name, **details: Location(id=name.lower(), name=name, **details)
        captain = make("The Captain", noted_as=["Mira", "The Captain"], corrected=["name"], joined=True)
        state = WorldState(**{kind: {"captain": captain, "ada": make("Mira", noted_as=["Ada"], other_names=["Ada"])}})
        notes = ChapterNotes(**{kind: [{"name": "Mira", "description": "A sailor"}]})
        forget(state, kind, "ada")
        remember(state, notes, 2)
        assert [(item.name, item.description) for item in getattr(state, kind).values()] == [("The Captain", "A sailor")]

    def test_all_names_of_someone_who_was_joined_come_back(self):
        """The name they have now is taken by somebody else here."""
        june = person("June", other_names=["Mira", "The Captain"], noted_as=["Mira", "The Captain"], corrected=["name"], joined=True)
        state = story(person("June", description="A cook"))
        state.absent_characters["mira"] = june
        for number, name in enumerate(("The Captain", "Mira"), 2):
            notes = ChapterNotes(characters=[{"name": name, "status": f"In chapter {number}"}])
            bring_back(state, notes, number)
            remember(state, notes, number)
        assert [(item.name, item.status) for item in state.characters.values()] == [("June", None), ("The Captain", "In chapter 3")]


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

        def send(method, path, latest="chapter-0001.md", **body):
            address = f"/api/worlds/{cfg.slug}/{path}"
            params = {} if latest is None else {"latest": latest}
            return client.request(method, address, params=params, **({"json": body} if body else {}))

        return send

    def test_the_next_chapter_is_told_the_corrections(self, send, stored_world):
        assert send("PUT", "characters/tomas", name="Tomas", description=" Ines's\nbrother ").status_code == 204
        assert send("PUT", "characters/tomas", status="at sea").status_code == 204
        assert send("PUT", "locations/mill", name="The Forge", description="Cold").status_code == 204
        assert send("PUT", "chapters/1/summary", summary=" Tomas is Ines's brother. ").status_code == 204
        state = load_world("harbor")[1]
        told = story_so_far(state, stored_world[2] / "chapters", "", 10_000)
        assert "- Tomas: Ines's brother After chapter 1: at sea\n" in told
        assert "- The Forge (called The Mill in earlier chapters): Cold" in told and "Tomas is Ines's brother." in told and "son" not in told

    def test_forgetting_someone_deletes_their_portrait(self, send, stored_world):
        assert send("DELETE", "characters/ines").status_code == 204
        assert send("DELETE", "locations/mill").status_code == 204
        state = load_world("harbor")[1]
        assert list(state.characters) == ["tomas"] and not state.locations
        assert not list((stored_world[2] / "media" / "portraits").iterdir())

    def test_an_entry_that_was_changed_elsewhere_is_not_joined_or_deleted(self, send):
        before = {"name": "Ines", "description": None, "looks": None, "status": None}
        assert send("PUT", "characters/ines", description="A groom").status_code == 204
        assert send("DELETE", "characters/ines", **before).status_code == 409
        assert send("POST", "characters/tomas/join", into="ines", into_shown=before).status_code == 409
        assert send("DELETE", "locations/mill", name="The Old Mill").status_code == 409
        now = {**before, "description": "A groom"}
        assert send("POST", "characters/tomas/join", into="ines", into_shown=now).status_code == 204
        assert send("DELETE", "characters/ines", **now).status_code == 204
        assert not load_world("harbor")[1].characters

    @pytest.mark.parametrize("kind", ["characters", "locations"])
    def test_a_join_from_another_page_is_not_deleted(self, send, stored_world, kind):
        cfg, state, _ = load_world("harbor")
        state.locations = {name: Location(id=name, name=name.title()) for name in ("tomas", "ines")}
        save_world("harbor", cfg, state)
        before = {"name": "Ines", "description": "Old", "other_names": []}
        assert send("PUT", f"{kind}/ines", description="Old").status_code == 204
        assert send("POST", f"{kind}/tomas/join", into="ines", into_shown=before).status_code == 204
        assert send("DELETE", f"{kind}/ines", **before).status_code == 409
        assert send("DELETE", f"{kind}/ines", **{**before, "other_names": ["Tomas"]}).status_code == 204

    def test_two_entries_are_only_joined_on_request(self, send):
        refused = send("PUT", "characters/tomas", name="Ines")
        assert refused.status_code == 409 and "Ines already exists" in refused.json()["detail"]
        assert send("POST", "characters/tomas/join", into="ines").status_code == 204
        assert list(load_world("harbor")[1].characters) == ["ines"]
        assert send("POST", "characters/ines/join", into="ines").status_code == 400
        assert send("POST", "locations/mill/join", into="ines").status_code == 404
        assert send("POST", "characters/tomas/join", into="ines").status_code == 404

    def test_a_join_says_why_the_name_is_refused(self, send):
        cfg, state, _ = load_world("harbor")
        state.chapters[0].other_versions = [after(1, person("Ines"), person("Ada"))]
        save_world("harbor", cfg, state)
        assert send("PUT", "characters/tomas", name="Ada").status_code == 204
        before = load_world("harbor")[1].to_dict()
        answer = send("POST", "characters/ines/join", into="tomas")
        assert answer.status_code == 409 and "has both Ines and Ada" in answer.json()["detail"]
        assert load_world("harbor")[1].to_dict() == before

    def test_joining_changes_everything_or_nothing(self, send, stored_world):
        changes = {"status": "at sea", "shown": {"status": None}}
        before = load_world("harbor")[1].to_dict()
        for into, more, status in (("nobody", {}, 404), ("tomas", {}, 400), ("ines", {"shown": {"status": "hurt"}}, 409)):
            answer = send("POST", "characters/tomas/join", into=into, changes={**changes, **more})
            assert answer.status_code == status and load_world("harbor")[1].to_dict() == before
        assert send("POST", "characters/tomas/join", into="ines", changes=changes).status_code == 204
        assert load_world("harbor")[1].characters["ines"].status == "at sea"

    def test_a_page_from_before_another_chapter_changes_nothing(self, send, stored_world):
        """Its status would replace the one from the new chapter."""
        before = load_world("harbor")[1].to_dict()
        for latest, reason in (
            ("", "has changed since"),
            ("chapter-0002.md", "has changed since"),
            ("chapter-0001-again.md", "has changed since"),
            (None, "from an older version of the app"),
        ):
            for answer in (
                send("PUT", "characters/tomas", latest, status="at home"),
                send("POST", "characters/tomas/join", latest, into="ines"),
                send("DELETE", "locations/mill", latest),
                send("PUT", "chapters/1/summary", latest, summary="Nothing"),
            ):
                assert answer.status_code == 409 and reason in answer.json()["detail"]
        assert load_world("harbor")[1].to_dict() == before
        cfg, state, _ = stored_world
        state.chapters.clear()
        state.characters["mara"] = person("Mara")
        save_world(cfg.slug, cfg, state)
        assert send("DELETE", "characters/mara", "").status_code == 204

    def test_a_correction_from_another_page_is_not_overwritten(self, send):
        """Only the fields that are changed count."""
        shown = {"description": "Ines's son"}
        assert send("PUT", "characters/tomas", description="A watchman", shown=shown).status_code == 204
        assert send("PUT", "characters/tomas", looks="tall", shown={"looks": None}).status_code == 204
        late = send("PUT", "characters/tomas", description="A groom", shown=shown)
        assert late.status_code == 409 and "changed somewhere else" in late.json()["detail"]
        tomas = load_world("harbor")[1].characters["tomas"]
        assert (tomas.description, tomas.looks) == ("A watchman", "tall")

        shown = "Tomas is Ines's son."
        assert send("PUT", "chapters/1/summary", summary="They meet.", shown=shown).status_code == 204
        assert send("PUT", "chapters/1/summary", summary="They part.", shown=shown).status_code == 409
        assert load_world("harbor")[1].chapters[0].summary == "They meet."

    def test_another_version_with_unknown_details_is_no_problem(self, send, stored_world):
        base = stored_world[2]
        cfg, state, _ = load_world("harbor")
        other = after(1, person("Olin", portrait="olin.png"))
        other.after["characters"]["olin"]["mood"] = "calm"
        del other.after["items"]
        state.chapters[0].other_versions.append(other)
        save_world(cfg.slug, cfg, state)
        (base / "media" / "portraits" / "olin.png").write_bytes(b"")
        assert send("PUT", "chapters/1/summary", summary="They meet.").status_code == 204
        assert (base / "media" / "portraits" / "olin.png").exists()

    @pytest.mark.parametrize(
        "path, body, status",
        [
            ("characters/nobody", {"name": "Bryn"}, 404),
            ("locations/tomas", {"name": "Bryn"}, 404),
            ("chapters/9/summary", {"summary": "Nothing"}, 404),
            ("characters/tomas", {"name": " "}, 400),
            ("chapters/1/summary", {"summary": " "}, 400),
            ("characters/tomas", {"looks": "x" * 2001}, 422),
            ("characters/tomas", {"name": "x" * 201}, 422),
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
        for number, entry_id in enumerate(("npc:mara", "mara", "mara/vell", "mara#1/portrait", "mara/portrait/previous", "mara/join")):
            state.characters[entry_id] = Character(id=entry_id, name=f"Mara {number}", previous_portrait="old.png")
        state.chapters.clear()
        save_world(cfg.slug, cfg, state)
        for entry_id in list(state.characters):
            path = f"characters/{quote(entry_id, safe='')}"
            assert send("PUT", path, "", description="A pilot").status_code == 204
            assert load_world(cfg.slug)[1].characters[entry_id].description == "A pilot"
            assert send("DELETE", path, "").status_code == 204
        assert not load_world(cfg.slug)[1].characters


def test_a_chapter_from_an_old_world_keeps_its_better_summary():
    old = {"number": 1, "title": "One", "filename": "1.md", "summary": "The first words", "ai_summary": "What happens"}
    assert Chapter.from_dict(old).summary == "What happens"
    assert Chapter.from_dict({**old, "ai_summary": None}).summary == "The first words"
