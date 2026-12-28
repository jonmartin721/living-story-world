"""What later chapters are told about earlier ones."""

import json

import pytest

from living_storyworld import generator
from living_storyworld.generator import write_chapter
from living_storyworld.memory import remember, shortened, story_so_far, with_looks, without_middle
from living_storyworld.models import Chapter, ChapterNotes, Character, Choice, WorldConfig, WorldState
from living_storyworld.providers.local import LocalProvider
from living_storyworld.providers.text import TextGenerationResult
from living_storyworld.settings import UserSettings


@pytest.fixture
def story(tmp_path):
    """Build a world with one summary and one text per chapter."""

    def build(*chapters):
        state = WorldState(next_chapter=len(chapters) + 1)
        for number, (summary, text) in enumerate(chapters, 1):
            chapter = Chapter(number=number, title=f"Title {number}", filename=f"{number}.md", summary=summary)
            (tmp_path / chapter.filename).write_text(f"# {chapter.title}\n\n{text}", encoding="utf-8")
            state.chapters.append(chapter)
        return state

    return build


FILLER = "Rain fell on the harbor all day and the boats stayed tied to their posts in the grey water."


def test_first_chapter_has_nothing_to_remember(tmp_path):
    assert story_so_far(WorldState(), tmp_path, "", 10_000) == ""


def test_previous_chapter_is_given_word_for_word(story, tmp_path):
    state = story(("Bryn arrives.", "Text."), ("Bryn meets Pax.", "Pax held out a brass key.\n\n“Take it,” he said."))
    text = story_so_far(state, tmp_path, "", 10_000)
    assert "Chapter 2: Title 2\n\nPax held out a brass key.\n\n“Take it,” he said." in text


def test_more_room_means_more_chapters_in_full(story, tmp_path):
    state = story(*((f"Summary {number}.", f"Opening {number}. {FILLER}") for number in range(1, 6)))
    small, large = (story_so_far(state, tmp_path, "", budget) for budget in (400, 10_000))
    assert "Opening 5." in small and "Opening 4." not in small
    assert "Summary 4." in small
    assert all(f"Opening {number}." in large for number in (3, 4, 5))
    assert "Summary 2." in large and "Summary 3." not in large


def test_long_previous_chapter_keeps_its_ending(story, tmp_path):
    state = story(("Long.", "\n\n".join([FILLER] * 40 + ["The gate opened."])))
    text = story_so_far(state, tmp_path, "", 2_000)
    assert "## How the previous chapter ended" in text
    assert "[...]" in text and "The gate opened." in text
    assert len(text) < 2_200
    assert "## Summary of the previous chapter\nChapter 1: Title 1\nLong." in story_so_far(state, tmp_path, "", 0)
    assert "## Previous chapter in full" in story_so_far(state, tmp_path, "", 10_000)


def test_notes_kept_in_an_old_chapter_are_not_repeated(story, tmp_path):
    state = story(("Old.", "The tide turned."))
    (tmp_path / "1.md").write_text('<!-- {"summary": "secret"} -->\n# Title 1\nThe tide turned.', encoding="utf-8")
    text = story_so_far(state, tmp_path, "", 10_000)
    assert "The tide turned." in text and "secret" not in text


def test_missing_chapter_file_falls_back_to_the_summary(story, tmp_path):
    state = story(("Bryn arrives.", "Text."))
    (tmp_path / "1.md").unlink()
    assert "Bryn arrives." in story_so_far(state, tmp_path, "", 10_000)


def test_the_choice_that_was_made_is_part_of_the_story(story, tmp_path):
    state = story(*((f"{number}.", "Text.") for number in range(4)))
    state.chapters[0].choices = [Choice(id="a", text="Open the gate"), Choice(id="b", text="Turn back")]
    state.chapters[0].selected_choice_id = "a"
    text = story_so_far(state, tmp_path, "", 10_000)
    assert "The reader then chose: Open the gate" in text and "Turn back" not in text


def test_relevant_old_chapters_win_when_space_is_short(story, tmp_path):
    summaries = [f"{FILLER} {FILLER} Day {number}." for number in range(1, 21)]
    summaries[1] = f"Oriel buries the obsidian compass under the lighthouse. {FILLER}"
    state = story(*((summary, "Short.") for summary in summaries))
    text = story_so_far(state, tmp_path, "Search for the obsidian compass", 2_500)
    assert "Oriel buries the obsidian compass" in text
    assert "Chapter 17: Title 17\nRain fell" in text  # recent
    assert "Chapter 5: Title 5\n\n" in text  # only its title fits
    assert len(text) < 2_800


def test_passages_come_from_earlier_chapters_when_there_is_room(story, tmp_path):
    promise = "“If the bell ever rings twice,” Oriel told her, “leave the island and do not look back for me.”"
    state = story(("One.", f"{FILLER}\n\n{promise}"), *((f"{number}.", FILLER) for number in range(4)))
    text = story_so_far(state, tmp_path, "The bell rings twice", 10_000)
    assert f"Chapter 1: {promise}" in text


def test_a_story_too_long_for_its_titles_still_fits(story, tmp_path):
    state = story(*((FILLER, "Short.") for _ in range(100)))
    assert len(story_so_far(state, tmp_path, "", 600)) < 800


def test_a_summary_without_spaces_is_not_cut_down_to_its_title(story, tmp_path):
    summary = "\u8239\u957f\u5728\u7801\u5934\u7b49\u7740\u3002" * 100
    text = story_so_far(story((summary, "The sailor saw a boat. " * 400)), tmp_path, "", 0)
    assert summary[:300] in text and summary not in text


def test_a_short_piece_without_spaces_is_not_empty():
    assert shortened("\u8d64\u3044\u9aea\u306e\u5973\u6027" * 9, 20) == ("\u8d64\u3044\u9aea\u306e\u5973\u6027" * 4)[:20] + "..."
    assert shortened("A tall woman with red hair", 20) == "A tall woman with..."


@pytest.mark.parametrize(
    "text, ending",
    [
        ("Rain fell. " * 100 + "She rowed.", "fell. Rain fell. She rowed."),
        ("Rain fell. " * 100 + "\u96e8\u304c\u964d\u3063\u305f\u3002" * 100 + " Rain.", "\u96e8\u304c\u964d\u3063\u305f\u3002 Rain."),
        ("Rain fell. " * 100 + "\n\n***", "fell. Rain fell. \n\n***"),
        ("Rain fell. " * 100 + "\n\nEnd.", "fell. Rain fell. \n\nEnd."),
    ],
)
def test_the_ending_of_a_long_paragraph_is_kept(text, ending):
    cut = without_middle(text, 300)
    assert cut.startswith("[...]\n\n") and cut.endswith(ending)
    assert 250 < len(cut) <= 300
    assert len(without_middle(text, 0)) < 10


def test_the_previous_chapter_is_more_than_the_sign_after_it(story, tmp_path):
    state = story(("Long.", "Rain fell. " * 400 + "\n\n***"))
    ending = story_so_far(state, tmp_path, "", 2_000).partition("## How the previous chapter ended\n")[2]
    assert ending.endswith("Rain fell. \n\n***\n\n") and 900 < len(ending) < 1100


class TestRemember:
    @pytest.mark.parametrize(
        "known, name, same",
        [
            ("Hollis", "Hollis Finch", True),
            ("An Nguyen", "An", True),
            ("A", "Agent A", True),
            ("The Baker", "An", False),
            ("An old woman", "An", False),
            ("A guard", "A", False),
            ("Hollis Finch", "Hollis", True),
            ("Hollis", "Hollis of the Orchard", True),
            ("Hollis's mother", "Mother", True),
            ("Hollis", "Hollis's mother", False),
            ("Hollis", "Hollis\u2019 mother", False),
            ("Hollis's mother", "Hollis", False),
            ("Hollis", "The mother of Hollis", False),
            ("Harbor", "Hollis of Harbor", False),
        ],
    )
    def test_relatives_are_not_mistaken_for_the_person(self, known, name, same):
        state = WorldState()
        for number, called in enumerate((known, name), 1):
            remember(state, ChapterNotes(characters=[{"name": called, "status": f"Status {number}."}]), number)
        assert [person.status for person in state.characters.values()] == (
            ["Status 2."] if same else ["Status 1.", "Status 2."]
        )

    def test_status_moves_on_and_description_stays(self):
        state = WorldState()
        remember(state, ChapterNotes(characters=[{"name": "Pax", "description": "A diver.", "status": "On the pier."}]), 1)
        remember(state, ChapterNotes(characters=[{"name": "pax", "description": "Someone else.", "status": "Lost at sea."}]), 3)
        (pax,) = state.characters.values()
        assert (pax.name, pax.description, pax.status, pax.last_seen) == ("Pax", "A diver.", "Lost at sea.", 3)

    @pytest.mark.parametrize(
        "known, seen, same",
        [
            (["Bryn Vale"], "Bryn", True),
            (["Bryn"], "Bryn Vale", True),
            (["Bryn Vale"], "Tomas Vale", False),
            (["Bryn Vale", "Tomas Vale"], "Vale", False),
        ],
    )
    def test_a_name_can_be_shortened(self, known, seen, same):
        state = WorldState(characters={name: Character(id=name, name=name) for name in known})
        remember(state, ChapterNotes(characters=[{"name": seen}]), 2)
        assert len(state.characters) == len(known) + (not same)

    @pytest.mark.parametrize("found", [["Ada Stone", "Ben Stone"], ["Ben Stone", "Ada Stone"]])
    def test_a_sibling_is_somebody_else(self, found):
        """Ada was only Stone until the reader changed her name."""
        ada = Character(id="stone", name="Ada Stone", other_names=["Stone"])
        state = WorldState(characters={ada.id: ada})
        remember(state, ChapterNotes(characters=[{"name": name, "status": f"{name} is here."} for name in found]), 2)
        assert {person.name: person.status for person in state.characters.values()} == {
            name: f"{name} is here." for name in found
        }

    @pytest.mark.parametrize("found", [["Alicia Cole", "Alice Bennett"], ["Alice Bennett", "Alicia Cole"], ["Alice Bennett"]])
    def test_somebody_new_with_an_earlier_first_name_is_somebody_else(self, found):
        alicia = Character(id="alice", name="Alicia", other_names=["Alice"], status="At home")
        state = WorldState(characters={alicia.id: alicia})
        remember(state, ChapterNotes(characters=[{"name": name, "status": f"{name} is here."} for name in found]), 2)
        assert {person.name: person.status for person in state.characters.values()} == {
            "Alicia": "Alicia Cole is here." if len(found) > 1 else "At home",
            "Alice Bennett": "Alice Bennett is here.",
        }

    @pytest.mark.parametrize("before", ["Dr Anne Stone", "Dr Stone"])
    @pytest.mark.parametrize("reverse", [False, True])
    def test_somebody_new_with_the_first_name_from_a_correction_is_somebody_else(self, before, reverse):
        anna = Character(id="anne", name="Anna", other_names=["Dr Anne Stone"])
        state = WorldState(characters={anna.id: anna})
        found = [{"name": name, "status": f"{name} is here."} for name in (before, "Anna Reed")]
        remember(state, ChapterNotes(characters=found[::-1] if reverse else found), 2)
        assert {person.name: person.status for person in state.characters.values()} == {
            "Anna": f"{before} is here.",
            "Anna Reed": "Anna Reed is here.",
        }
        # Without her earlier name in the notes, more than the new one is still her.
        remember(state, ChapterNotes(characters=[{"name": "Captain Anna"}]), 3)
        assert (len(state.characters), anna.last_seen) == (2, 3)

    @pytest.mark.parametrize("found", [["Ada Stone", "Stone"], ["Stone", "Ada Stone"]])
    def test_a_name_can_get_shorter_and_longer_in_the_same_chapter(self, found):
        state = WorldState()
        for number, called in enumerate((["Ada", "Dr Ben Stone"], ["Dr Stone"], found), 1):
            remember(state, ChapterNotes(characters=[{"name": name} for name in called]), number)
        assert [(person.name, person.last_seen) for person in state.characters.values()] == [("Ada", 3), ("Dr Ben Stone", 3)]

    def test_similar_places_stay_apart(self):
        state = WorldState()
        remember(state, ChapterNotes(locations=[{"name": "Harbor"}, {"name": "Harbor Gate"}, {"name": "The harbor"}]), 1)
        assert list(state.locations) == ["harbor", "harbor-gate"]

    def test_names_without_latin_letters_get_their_own_entries(self):
        state = WorldState()
        remember(state, ChapterNotes(characters=[{"name": "Мира"}, {"name": "Олег"}]), 1)
        assert [person.name for person in state.characters.values()] == ["Мира", "Олег"]


def test_looks_stay_as_they_were_first_described():
    state = WorldState()
    remember(state, ChapterNotes(characters=[{"name": "Bryn", "looks": "Red hair."}]), 1)
    remember(state, ChapterNotes(characters=[{"name": "Bryn", "looks": "Black hair."}, {"name": "Pax"}]), 2)
    assert [person.looks for person in state.characters.values()] == ["Red hair.", None]
    remember(state, ChapterNotes(characters=[{"name": "Pax", "looks": "Bald."}]), 3)
    assert state.characters["pax"].looks == "Bald."


@pytest.mark.parametrize(
    "scene, drawn",
    [
        ("Peto Thorne opens the red door. Thorne steps in.", "Peto Thorne (broad) opens the red door. Thorne steps in."),
        ("Thorne rows while Tom sleeps.", "Thorne (broad) rows while Tom (bald) sleeps."),
        ("Mrs. Aldrich reads Thorne's letter.", "Mrs. Aldrich (thin) reads Thorne's letter."),
        ("Old nets hang by an empty pier.", "Old nets hang by an empty pier."),
        # The two Aldriches can only be told apart by their full names.
        ("Aldrich waits on the stairs.", "Aldrich waits on the stairs."),
        ("Tomas and Ada wave.", "Tomas and Ada wave."),
    ],
)
def test_the_people_in_a_picture_are_described(scene, drawn):
    looks = {"Peto Thorne": "broad.", "Mrs. Aldrich": "thin", "Mr. Aldrich": "short", "Old Tom": "bald", "Ada": None}
    state = WorldState(characters={name: Character(id=name, name=name, looks=text) for name, text in looks.items()})
    assert with_looks(scene, state) == drawn


def test_one_long_description_leaves_room_for_everyone_else(tmp_path):
    long = "very old " * 220
    vera = Character(id="vera", name="Captain Vera", description=long, looks=long, status=long, last_seen=2)
    cora = Character(id="cora", name="Cora", description="A baker", last_seen=1)
    chapters = [Chapter(number=1, title="One", filename="1.md", summary="They meet.")]
    state = WorldState(characters={"vera": vera, "cora": cora}, chapters=chapters)
    told = story_so_far(state, tmp_path, "", 8000)
    assert "- Captain Vera: very old" in told and "After chapter 2: very old" in told
    assert "- Cora: A baker\n" in told
    assert len(told) < 2000


@pytest.mark.parametrize("provider, context", [("local", 4096), ("local", 8192), ("ollama", 32768), ("openrouter", 32768)])
@pytest.mark.parametrize("length", ["short", "long"])
def test_the_prompt_leaves_room_for_the_reply(story, tmp_path, monkeypatch, provider, context, length):
    state = story(*((f"{FILLER} {FILLER}", "\n\n".join([FILLER] * 80)) for _ in range(40)))
    (tmp_path / "chapters").mkdir()
    for chapter in state.chapters:
        (tmp_path / chapter.filename).rename(tmp_path / "chapters" / chapter.filename)
    settings = UserSettings(text_provider=provider, openrouter_api_key="key")
    prompts = []

    def ask(messages, *args, **kwargs):
        prompts.append("".join(message["content"] for message in messages))
        return TextGenerationResult("A plan or a chapter. " * 200, provider, "model", 0.0)

    monkeypatch.setattr(generator, "load_user_settings", lambda: settings)
    monkeypatch.setattr(LocalProvider, "context_for", lambda self, model: context)
    monkeypatch.setattr(generator, "ask", ask)
    write_chapter(tmp_path, WorldConfig(title="Harbor", slug="harbor", theme="Rain"), state, chapter_length=length)
    assert len(prompts) == 2
    tokens = max(map(len, prompts)) / 3.6
    assert tokens < context - min({"short": 500, "long": 2000}[length] * 2.5, context / 2) + 200


def test_languages_without_spaces_get_less_of_the_story(story, tmp_path, monkeypatch):
    def longest(line):
        state = story(*(("", "\n\n".join([line] * 300)) for _ in range(5)))
        (tmp_path / "chapters").mkdir(exist_ok=True)
        for chapter in state.chapters:
            (tmp_path / chapter.filename).replace(tmp_path / "chapters" / chapter.filename)
        prompts = []

        def ask(messages, *args, **kwargs):
            prompts.append(messages[1]["content"])
            return TextGenerationResult("A plan or a chapter.", "local", "model", 0.0)

        monkeypatch.setattr(generator, "ask", ask)
        write_chapter(tmp_path, WorldConfig(title="Harbor", slug="harbor", theme="Rain"), state)
        return max(map(len, prompts))

    monkeypatch.setattr(generator, "load_user_settings", lambda: UserSettings(text_provider="local"))
    monkeypatch.setattr(LocalProvider, "context_for", lambda self, model: 8192)
    japanese = longest("港には一日中雨が降り、船は灰色の水の中で杭につながれたままだった。")
    assert japanese < 8192 < longest(FILLER)


def test_people_from_older_worlds_still_load():
    old = {"characters": {"bryn": {"id": "bryn", "name": "Bryn", "description": "A lamplighter."}}}
    person = WorldState.from_dict(json.loads(json.dumps(old))).characters["bryn"]
    assert (person.status, person.last_seen) == (None, None)
def test_the_status_of_people_from_older_worlds_is_what_is_true_now(tmp_path):
    """They don't say which chapter they were last in."""
    bryn = Character(id="bryn", name="Bryn", description="A lamplighter.", status="at sea")
    state = WorldState(characters={bryn.id: bryn}, chapters=[Chapter(number=1, title="One", filename="1.md")])
    assert "- Bryn: A lamplighter. Now: at sea\n" in story_so_far(state, tmp_path, "", 4_000)




def test_long_chapter_with_single_line_breaks_still_gives_its_ending(story, tmp_path):
    state = story(("Bryn arrives.", "\n".join([FILLER] * 200 + ["The bell rang twice."])))
    assert "The bell rang twice." in story_so_far(state, tmp_path, "", 4_000)
