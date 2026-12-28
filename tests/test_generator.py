"""Chapter writing: what the model is asked, how its replies are read and what is saved."""

import json
import re
from pathlib import Path
from typing import NamedTuple, Optional
from unittest.mock import MagicMock, patch

import pytest

from living_storyworld import generator
from living_storyworld.exceptions import GenerationStopped, LivingStoryworldError
from living_storyworld.generator import (
    ask_for_json,
    generate_chapter,
    persist_generated_chapter,
    resolve_image_model,
    resolve_text_model,
    take_notes,
    world_model,
    write_chapter,
)
from living_storyworld.models import (
    Chapter,
    ChapterNotes,
    Character,
    Choice,
    GeneratedChapterDraft,
    Location,
    WorldConfig,
    WorldState,
)
from living_storyworld.prompts import PLANNER, Revision, chapter_messages, notes_messages, notes_schema
from living_storyworld.providers.text import TextGenerationResult
from living_storyworld.settings import UserSettings

NOTES = {
    "summary": "Bryn finds the lantern.",
    "characters": [
        {
            "name": "Bryn",
            "description": "A lamplighter.",
            "looks": "A tall woman with cropped red hair and a tarred coat.",
            "status": "At the pier with the lantern.",
        }
    ],
    "locations": [{"name": "The Pier", "description": "Half of it is under water."}],
    "image_prompt": "A lamplighter lifts a lantern from dark water.",
    "choices": [
        {"text": "Light the lantern", "description": "Someone may see it."},
        {"text": "Hide it", "description": "It is safer."},
        {"text": "Throw it back", "description": "The tide will take it."},
    ],
}


class Partly(NamedTuple):
    """A reply that ended early. A dropped one is only seen while it arrives."""

    text: str
    problem: Optional[LivingStoryworldError]
    dropped: bool


@pytest.fixture
def model(monkeypatch):
    """A writing provider whose replies are set by the test. model.requests records what it was asked.

    Plans have their own reply and record, so tests about the chapter only see the chapter.
    """
    provider = MagicMock()
    provider.context_for.return_value = 8192
    provider.replies = []
    provider.requests = []
    provider.plan = "Wants: to light the lantern."
    provider.planning = []

    def generate(messages, **options):
        if messages[0]["content"].startswith(PLANNER):
            provider.planning.append({"messages": messages, **options})
            return TextGenerationResult(provider.plan, "local", "story-model", 0.0)
        provider.requests.append({"messages": messages, **options})
        reply = provider.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, Partly):
            for end in range(1000, len(reply.text) + 1000, 1000):
                options["on_text"](reply.text[:end])
            if reply.dropped:
                raise reply.problem
            return TextGenerationResult(reply.text, "local", "story-model", 0.0, reply.problem)
        return TextGenerationResult(reply, "local", "story-model", 0.0)

    provider.generate.side_effect = generate
    settings = UserSettings(text_provider="local", local_api_key="key")
    monkeypatch.setattr(generator, "load_user_settings", lambda: settings)
    monkeypatch.setattr(generator, "get_text_provider", lambda name, **options: provider)
    provider.settings = settings
    return provider


def prompt(cfg, state=None, story_so_far="", **options):
    system, user = chapter_messages(cfg, state or WorldState(), story_so_far, **options)
    assert (system["role"], user["role"]) == ("system", "user")
    return system["content"], user["content"]


def world(**changes):
    return WorldConfig(**{"title": "Harbor", "slug": "harbor", "theme": "A flooded city", **changes})


class TestChapterPrompt:
    def test_includes_everything_the_author_wrote(self):
        cfg = world(memory="The gates are locked.", authors_note="Keep it tense.", world_instructions="Use British spelling.")
        system, user = prompt(
            cfg, story_so_far="## Story so far\nBryn arrived.\n\n", focus="The lost key", global_instructions="No dreams."
        )
        assert "Use British spelling." in system and "No dreams." in system
        for text in ("Harbor", "A flooded city", "The gates are locked.", "Keep it tense.", "Bryn arrived.", "The lost key"):
            assert text in user

    def test_empty_sections_are_left_out(self):
        user = prompt(world())[1]
        assert "## Lore" not in user and "## Author's note" not in user and "## Focus" not in user

    @pytest.mark.parametrize(
        "level, expected", [("general", "all ages"), ("teen", "young adults"), ("mature", "adults"), ("explicit", "unrestricted")]
    )
    def test_maturity(self, level, expected):
        assert expected in prompt(world(maturity_level=level))[0]

    @pytest.mark.parametrize("length, words", [("short", "500"), ("medium", "1,000"), ("long", "2,000"), ("unknown", "1,000")])
    def test_length(self, length, words):
        assert f"about {words} words" in prompt(world(), chapter_length=length)[1]

    def test_only_the_first_chapter_gets_an_opening(self):
        assert "This is the first chapter" in prompt(world())[1]
        state = WorldState(chapters=[Chapter(number=1, title="One", filename="1.md")], next_chapter=2)
        user = prompt(world(), state)[1]
        assert "This is the first chapter" not in user
        assert "Write chapter 2" in user and "Continue from the moment" in user

    def test_new_people_get_different_names_in_each_world_and_chapter(self):
        def names(slug, chapter):
            user = prompt(world(slug=slug), WorldState(next_chapter=chapter))[1]
            return tuple(re.findall(r"(\w) \((\d) letters\)", user))

        assert len(names("harbor", 1)) == 5 and names("harbor", 1) == names("harbor", 1)
        assert len({names("harbor", 1), names("harbor", 2), names("orchard", 1)}) == 3

    def test_the_readers_choice_leads_the_chapter(self):
        choices = [Choice(id="a", text="Open the gate", description="The water waits."), Choice(id="b", text="Turn back")]
        state = WorldState(
            chapters=[Chapter(number=1, title="One", filename="1.md", choices=choices, selected_choice_id="a")], next_chapter=2
        )
        user = prompt(world(enable_choices=True), state)[1]
        assert "Open the gate\nThe water waits." in user
        assert "Turn back" not in user
        assert "The reader decides what comes next" in user


    def test_the_readers_own_words_replace_the_choice(self):
        choices = [Choice(id="a", text="Open the gate")]
        latest = Chapter(number=1, title="One", filename="1.md", choices=choices, own_choice="The bridge falls down.")
        user = prompt(world(enable_choices=True), WorldState(chapters=[latest], next_chapter=2))[1]
        assert "The bridge falls down.\nThis happens in this chapter." in user
        assert "Open the gate" not in user


class TestWriteChapter:
    def test_returns_the_prose_and_its_title(self, model):
        model.replies = ["# The Lantern\n\nBryn climbed the pier."]
        seen = []
        draft = write_chapter(Path("unused"), world(), WorldState(), on_text=seen.append)
        assert (draft.title, draft.markdown) == ("The Lantern", "# The Lantern\n\nBryn climbed the pier.")
        assert (draft.text_model_used, draft.warning) == ("story-model", "")
        model.requests[0]["on_text"]("# The")
        assert seen[-1] == "# The"
        assert model.requests[0]["schema"] is None

    def test_plans_the_chapter_first_without_showing_the_plan(self, model):
        model.replies = ["# The Lantern\n\nBryn climbed the pier."]
        seen = []
        write_chapter(Path("unused"), world(memory="The gates are locked."), WorldState(), focus="The lost key", on_text=seen.append)
        (planning,), (writing,) = model.planning, model.requests
        for text in ("Plan chapter 1", "The gates are locked.", "The lost key"):
            assert text in planning["messages"][1]["content"]
        planning["on_text"]("Wants: to light")
        assert set(seen) == {""}
        assert "## Plan for this chapter\nWants: to light the lantern." in writing["messages"][1]["content"]

    def test_a_change_revises_the_chapter_instead_of_planning_a_new_one(self, model):
        model.replies = ["# The Lantern\n\nBryn climbed the pier in the rain."]
        current = "# The Lantern\n\nBryn climbed the pier."
        write_chapter(Path("unused"), world(), WorldState(), revision=Revision(current, "Make it rain."))
        assert not model.planning
        user = model.requests[0]["messages"][1]["content"]
        assert f"## Chapter 1 as it is now\n{current}\n\n## The change the reader asks for\nMake it rain." in user
        assert "Keep the length about the same" in user and "1,000 words" not in user

    def test_a_long_plan_does_not_crowd_out_the_story(self, model):
        model.plan = "Wants: " + "a lantern " * 1000
        model.replies = ["# The Lantern\n\nBryn climbed the pier."]
        write_chapter(Path("unused"), world(), WorldState())
        assert model.requests[0]["messages"][1]["content"].count("a lantern") < 210

    @pytest.mark.parametrize(
        "reply, title, markdown",
        [
            ("# Chapter 3: The Gate\nIt opened.", "The Gate", "# The Gate\n\nIt opened."),
            ("## Chapter Three — The Gate\n\nIt opened.", "The Gate", "# The Gate\n\nIt opened."),
            ("**The Gate**\n\nIt opened.", "The Gate", "# The Gate\n\nIt opened."),
            ("```markdown\n# The Gate\nIt opened.\n```", "The Gate", "# The Gate\n\nIt opened."),
            ('<!-- {"summary": "x"} -->\n# The Gate\nIt opened.', "The Gate", "# The Gate\n\nIt opened."),
            ("It opened.\n\nThen it closed.", "Chapter 1", "It opened.\n\nThen it closed."),
            ("Here is the chapter:\n\n# The Gate\n\nIt opened.", "The Gate", "# The Gate\n\nIt opened."),
            ("# Chapter 1:\n\nIt opened.", "Chapter 1", "# Chapter 1\n\nIt opened."),
            ("# The Gate\nIt opened.\nThen it closed.", "The Gate", "# The Gate\n\nIt opened.\n\nThen it closed."),
            ("# The Gate\n\n3. 2. 1. Go.\n\n1. A lamp", "The Gate", "# The Gate\n\n3\\. 2. 1. Go.\n\n1. A lamp"),
        ],
    )
    def test_tidies_what_models_put_around_a_chapter(self, model, reply, title, markdown):
        model.replies = [reply]
        draft = write_chapter(Path("unused"), world(), WorldState())
        assert (draft.title, draft.markdown) == (title, markdown)

    @pytest.mark.parametrize("reply", ["# The Gate", "# The Gate\n\n<!-- The end -->", "```markdown\n# The Gate\n```"])
    def test_a_title_is_not_a_chapter(self, model, reply):
        model.replies = [reply]
        with pytest.raises(LivingStoryworldError, match="a title but no chapter"):
            write_chapter(Path("unused"), world(), WorldState())

    @pytest.mark.parametrize("dropped", [False, True], ids=["ended early", "connection lost"])
    def test_a_chapter_that_was_cut_off_is_kept_with_a_warning(self, model, dropped):
        lost = LivingStoryworldError("The server is gone", help_text="Start it")
        model.replies = [Partly("# The Gate\n\n" + "Rain fell. " * 60 + "He entered the", lost, dropped)]
        draft = write_chapter(Path("unused"), world(), WorldState(next_chapter=4))
        assert draft.markdown == "# The Gate\n\n" + ("Rain fell. " * 60).strip()
        assert draft.warning == "Chapter 4 ends early. The server is gone. Start it. Rewrite it to try again."

    @pytest.mark.parametrize("dropped", [False, True], ids=["ended early", "connection lost"])
    def test_a_few_words_are_not_a_chapter(self, model, dropped):
        lost = LivingStoryworldError("The server is gone")
        model.replies = [Partly("# The Gate\n\nRain fell. He entered the", lost, dropped)]
        with pytest.raises(LivingStoryworldError, match="The server is gone"):
            write_chapter(Path("unused"), world(), WorldState())

    def test_a_model_that_repeats_itself_is_stopped(self, model):
        model.replies = [Partly("# The Gate\n\n" + "Rain fell. " * 10_000, None, False)]
        draft = write_chapter(Path("unused"), world(), WorldState(), chapter_length="short")
        assert "The model did not stop writing" in draft.warning

    @pytest.mark.parametrize("chapter", ["\u96e8\u304c\u964d\u3063\u305f\u3002" * 700, "# The Gate\n\nRain fell."])
    def test_a_rewrite_can_be_much_longer_than_the_words_before_it(self, model, chapter):
        """Chinese and Japanese have no spaces to count words by, and a chapter that broke off has few words."""
        model.replies = [f"# The Gate\n\n{chr(0x96e8) * 4999}\u3002"]
        draft = write_chapter(Path("unused"), world(), WorldState(), revision=Revision(chapter, "Go on"))
        assert len(draft.markdown) == 5000 + len("# The Gate\n\n") and not draft.warning

    def test_a_chapter_does_not_end_with_a_title(self, model):
        model.replies = [Partly("Rain fell. " * 60 + "He met Mr. Tho", LivingStoryworldError("Gone"), False)]
        assert write_chapter(Path("unused"), world(), WorldState()).markdown.endswith("Rain fell.")

    def test_nothing_is_asked_after_a_stop(self, model):
        model.replies = ["# The Gate\n\nRain fell.", json.dumps(NOTES)]
        stopped = MagicMock()

        def plan_then_stop(messages, *, on_text, **options):
            on_text("Wants")
            stopped.side_effect = GenerationStopped
            return TextGenerationResult("Wants", "local", "story-model", 0.0)

        with patch.object(model, "generate", side_effect=plan_then_stop) as generate, pytest.raises(GenerationStopped):
            write_chapter(Path("unused"), world(), WorldState(), on_text=stopped)
        assert generate.call_count == 1
        with pytest.raises(GenerationStopped):
            take_notes(world(), WorldState(), "Rain.", on_text=stopped)
        assert not model.requests

    @pytest.mark.parametrize(
        "context, paragraphs, warned",
        [
            (4096, ["Rain fell. " * 10] * 200, True),
            (4096, ["Rain fell. " * 1000], True),
            (2048, ["Rain fell. " * 1000], True),
            (4096, ["Rain fell. " * 10], False),
            (8192, ["Rain fell. " * 10] * 450, False),
        ],
    )
    def test_warns_when_a_small_context_cuts_the_last_chapter(self, model, tmp_path, context, paragraphs, warned):
        (tmp_path / "chapters").mkdir()
        (tmp_path / "chapters" / "1.md").write_text("# One\n\n" + "\n\n".join(paragraphs))
        long = Chapter(number=1, title="One", filename="1.md", summary="It rains. " * 1000)
        model.context_for.return_value = context
        model.replies = ["# Two\n\nBryn rows out."]
        warning = write_chapter(tmp_path, world(), WorldState(next_chapter=2, chapters=[long])).warning
        assert (f"{context:,} tokens" in warning) == warned
        assert generator._prompt_tokens(model.requests[0]["messages"]) < context


    def test_fields_that_leave_no_room_for_the_story_are_pointed_out(self, model, tmp_path):
        (tmp_path / "chapters").mkdir()
        (tmp_path / "chapters" / "1.md").write_text("# One\n\n" + "Rain fell all day.\n\n" * 500, encoding="utf-8")
        state = WorldState(chapters=[Chapter(number=1, title="One", filename="1.md")], next_chapter=2)
        model.replies = ["# Two\n\nBryn rows out."] * 2
        assert not write_chapter(tmp_path, world(memory="A harbor. " * 100), state).warning
        assert "8,192 tokens" in write_chapter(tmp_path, world(memory="A harbor. " * 1000), state).warning
        full = world(memory="A harbor. " * 1000, authors_note="Tense. " * 700, world_instructions="Slow. " * 800)
        with pytest.raises(LivingStoryworldError, match="context size of more than"):
            write_chapter(tmp_path, full, state, focus="The gate. " * 1000)
        assert len(model.requests) == 2

    @pytest.mark.parametrize("context", [2048, 4096, 8192])
    @pytest.mark.parametrize("dense", ["lore", "summary", "plan", "ending", "people"])
    def test_the_request_fits_with_parts_in_another_alphabet(self, model, tmp_path, monkeypatch, context, dense):
        rain, storm = "Rain fell all day. ", "\u96e8\u304c\u964d\u3063\u3066\u3044\u305f\u3002"
        part = {name: (storm if name == dense else rain) for name in ("lore", "summary", "plan", "ending", "people")}
        (tmp_path / "chapters").mkdir()
        text = "\n\n".join(["# One", *[rain * 5] * 60, *[part["ending"] * 5] * 60])
        (tmp_path / "chapters" / "1.md").write_text(text, encoding="utf-8")
        one = Chapter(number=1, title="One", filename="1.md", summary=part["summary"] * 100)
        people = {str(n): Character(id=str(n), name=f"Bryn{n}", description=part["people"] * 9, last_seen=1) for n in range(90)}
        model.context_for.return_value = context
        model.replies = ["# Two\n\nBryn rows out."]
        written = TextGenerationResult("# Two\n\nBryn rows out.", "local", "story-model", 0.0)
        planned = TextGenerationResult(part["plan"] * 300, "local", "story-model", 0.0)
        requests = []

        def generate(messages, *args, **kwargs):
            requests.append(messages)
            return planned if PLANNER in messages[0]["content"] else written

        monkeypatch.setattr(model, "generate", generate)
        state = WorldState(next_chapter=2, chapters=[one], characters=people)
        write_chapter(tmp_path, world(memory=part["lore"] * 10), state)
        assert len(requests) == 2
        for messages in requests:
            assert generator._prompt_tokens(messages) + generator.SHORTEST_REPLY_TOKENS <= context
        assert part["plan"] * 5 in requests[1][1]["content"]

    @pytest.mark.parametrize("context", [2048, 4096, 8192])
    def test_the_writer_always_knows_some_of_the_story(self, model, tmp_path, context):
        one = Chapter(number=1, title="One", filename="1.md", summary="The lighthouse keeper is Anna. " * 11)
        state = WorldState(next_chapter=2, chapters=[one])
        model.context_for.return_value = context
        asked, lore = 0, "A lone boat. "
        for length in range(50, context // 4, 3):
            model.replies = ["Anna leaves.", "# Two\n\nAnna rows out."]
            before = len(model.requests)
            try:
                write_chapter(tmp_path, world(memory=lore * length), state)
            except LivingStoryworldError as exc:
                assert "needs a context size" in str(exc) and len(model.requests) == before
                break
            for request in model.requests[before:]:
                assert "The lighthouse keeper is Anna. The" in request["messages"][1]["content"]
                assert generator._prompt_tokens(request["messages"]) + generator.SHORTEST_REPLY_TOKENS <= context
            asked = length
        assert asked and length > asked

    def test_the_context_size_is_the_one_of_the_worlds_own_model(self, model):
        model.settings.default_text_model = "everyday-model"
        model.replies = ["# One\n\nRain."]
        write_chapter(Path("unused"), world(text_model="story-model", text_provider="local"), WorldState())
        model.context_for.assert_called_once_with("story-model")
        assert model.requests[0]["model"] == "story-model"


class TestTakeNotes:
    def test_reads_the_reply(self, model):
        model.replies = [json.dumps(NOTES)]
        notes = take_notes(world(enable_choices=True), WorldState(), "# The Lantern\n\nBryn climbed.")
        assert notes.summary == "Bryn finds the lantern."
        assert notes.characters == NOTES["characters"]
        assert [(choice.id, choice.text) for choice in notes.choices] == [
            ("choice-1", "Light the lantern"),
            ("choice-2", "Hide it"),
            ("choice-3", "Throw it back"),
        ]
        assert model.requests[0]["schema"] == notes_schema(with_choices=True)
        assert "Bryn climbed." in model.requests[0]["messages"][1]["content"]

    def test_choices_are_only_asked_for_when_they_are_on(self, model):
        model.replies = [json.dumps(NOTES)]
        assert take_notes(world(), WorldState(), "Story").choices == []
        assert "choices" not in model.requests[0]["schema"]["properties"]
        assert "choices" not in notes_messages(world(), "Story")[1]["content"]

    def test_the_request_fits_however_much_the_notes_have(self, model):
        looks = "a tall woman with cropped red hair and a tarred coat " * 4
        names = [f"Bryn{number}" for number in range(200)]
        state = WorldState(
            characters={name: Character(id=name, name=name, looks=looks, last_seen=number) for number, name in enumerate(names)},
            locations={f"pier-{number}": Location(id=f"pier-{number}", name=f"Pier {number}") for number in range(200)},
        )
        chapter = "\n\n".join(["Bryn3 opens.", *["Rain fell on Pier 7 all day long."] * 900, "Bryn4 closes."])
        for text in (chapter[:6000], chapter):
            model.replies = [json.dumps(NOTES)]
            take_notes(world(), state, text)
            asked = "".join(message["content"] for message in model.requests[-1]["messages"])
            assert len(asked) / 3.6 + 1200 <= 8192
            assert "- Bryn3. Looks: a tall woman" in asked and "Pier 7, Pier" in asked
        assert "Bryn3 opens." in asked and "[...]" in asked and "Bryn4 closes." in asked

    @pytest.mark.parametrize(
        "context, sentence, name",
        [
            (2048, "Bryn climbed up to the lantern and saw the water rise. " * 2, "Bryn"),
            (2048, "Bryn climbed up to the lantern and saw the water rise. " * 60, "Bryn"),
            (2048, "\u96e8\u304c\u964d\u3063\u3066\u3044\u305f\u3002" * 35, "Bryn"),
            (3072, "\u96e8\u304c\u964d\u3063\u3066\u3044\u305f\u3002" * 14, "\u6d77\u6597\u6625\u4e00"),
            (3072, "Bryn climbed up to the lantern and saw the water rise. " * 2, "\u6d77\u6597\u6625\u4e00"),
        ],
    )
    @pytest.mark.parametrize("people", [0, 200])
    def test_a_small_context_mostly_goes_to_the_chapter(self, model, context, sentence, name, people):
        model.context_for.return_value = context
        model.replies = [json.dumps(NOTES)]
        everyone = {str(number): Character(id=str(number), name=f"{name}{number}", looks="tall") for number in range(people)}
        paragraphs = [f"{number}. {sentence.strip()}" for number in range(1, 5)]
        take_notes(world(enable_choices=True), WorldState(characters=everyone), "\n\n".join(paragraphs))
        asked = model.requests[-1]["messages"]
        assert generator._prompt_tokens(asked) + generator.NOTES_TOKENS <= context
        text = asked[1]["content"].partition("## Chapter\n")[2].partition("\n\n## ")[0]
        assert len(text) > 180 and text.endswith(paragraphs[-1][-40:])

    @pytest.mark.parametrize(
        "context, beginning, ending",
        [
            (4096, "Sea. " * 4800, "\u4e00\u9635\u6d77\u98ce\u5439\u6765\u3002" * 700),
            (8192, "A storm. " * 3000, "\u6d77\u6d6a\u62cd\u6253\u7740\u8239\u8237\u3002" * 1100),
            (8192, "\u6d77\u6d6a\u62cd\u6253\u7740\u8239\u8237\u3002" * 1100, "A storm. " * 3000),
        ],
    )
    @pytest.mark.parametrize("name", ["Bryn", "\u6d77\u6597\u6625\u4e00"])
    def test_the_request_fits_when_the_ending_is_in_another_alphabet(self, model, context, beginning, ending, name):
        model.context_for.return_value = context
        model.replies = [json.dumps(NOTES)]
        named = [*[f"Olin{number}" for number in range(90)], *[f"{name}{number}" for number in range(90)]]
        everyone = {key: Character(id=key, name=key, looks="tall", last_seen=90 - number) for number, key in enumerate(named)}
        take_notes(world(enable_choices=True), WorldState(characters=everyone), f"# Sea\n\n{beginning}{ending}")
        asked = model.requests[-1]["messages"]
        assert generator._prompt_tokens(asked) + generator.NOTES_TOKENS <= context
        assert ending[-200:].strip() in asked[1]["content"]

    def test_no_notes_are_made_up_when_the_chapter_does_not_fit(self, model):
        model.context_for.return_value = 1900
        with pytest.raises(LivingStoryworldError, match="context size of 1,900 tokens is too small"):
            take_notes(world(enable_choices=True), WorldState(), "\u96e8\u304c\u964d\u3063\u305f\u3002" * 300)
        assert not model.requests

    @pytest.mark.parametrize("reply", ["```json\n{}\n```", "Here you go: {} Enjoy!"])
    def test_accepts_json_with_something_around_it(self, model, reply):
        model.replies = [reply.replace("{}", json.dumps(NOTES))]
        assert take_notes(world(), WorldState(), "Story").summary == "Bryn finds the lantern."

    def test_skips_entries_without_a_name(self, model):
        model.replies = [json.dumps({**NOTES, "characters": [{"name": " "}, "Bryn", {"name": "Pax", "status": None}], "locations": None})]
        notes = take_notes(world(), WorldState(), "Story")
        assert notes.characters == [{"name": "Pax"}]
        assert notes.locations == []

    @pytest.mark.parametrize("unusable", ["No.", "[]", '{"summary": ""}', json.dumps({**NOTES, "choices": []})])
    def test_asks_once_more_before_giving_up(self, model, unusable):
        cfg = world(enable_choices=True)
        model.replies = [unusable, json.dumps(NOTES)]
        assert take_notes(cfg, WorldState(), "Story").choices

    @pytest.mark.parametrize("unusable", ["No.", "[]"])
    def test_replies_that_are_not_notes_are_an_error(self, model, unusable):
        model.replies = [unusable, unusable]
        with pytest.raises(LivingStoryworldError, match="format the app needs"):
            take_notes(world(), WorldState(), "Story")

    def test_keeps_what_is_usable_when_a_part_stays_missing(self, model):
        one_choice = json.dumps({**NOTES, "choices": NOTES["choices"][:1]})
        model.replies = [one_choice, one_choice]
        notes = take_notes(world(enable_choices=True), WorldState(), "Story")
        assert (notes.summary, notes.characters, notes.choices) == (NOTES["summary"], NOTES["characters"], [])

        no_summary = json.dumps({**NOTES, "summary": None})
        model.replies = [no_summary, no_summary]
        notes = take_notes(world(enable_choices=True), WorldState(), "Story")
        assert (notes.summary, len(notes.choices)) == ("", 3)

    def test_drops_half_an_emoji_that_could_not_be_saved(self, model):
        model.replies = [json.dumps(NOTES).replace("the lantern.", "the lantern.\\ud83d")]
        assert take_notes(world(), WorldState(), "Story").summary == "Bryn finds the lantern."


class TestAsk:
    def test_errors_are_written_for_the_reader(self, model):
        model.replies = [KeyError("choices")]
        with pytest.raises(LivingStoryworldError) as error:
            write_chapter(Path("unused"), world(), WorldState())
        assert error.value.user_message == "Unexpected error with Local OpenAI-compatible server"

    def test_stopping_is_not_an_error(self, model):
        model.replies = [GenerationStopped()]
        with pytest.raises(GenerationStopped):
            ask_for_json([{"role": "user", "content": "Notes"}], {}, 0.3, dict)
        assert len(model.requests) == 1

    def test_a_second_try_goes_to_the_same_service(self, model, monkeypatch):
        settings = iter([UserSettings(text_provider="local"), UserSettings(text_provider="gemini")])
        monkeypatch.setattr(generator, "load_user_settings", lambda: next(settings))
        services = []
        writing_provider = generator._writing_provider

        def remember(settings):
            services.append(settings.text_provider)
            return writing_provider(settings)

        monkeypatch.setattr(generator, "_writing_provider", remember)
        model.replies = ["Not JSON", '{"title": "Harbor"}']
        assert ask_for_json([{"role": "user", "content": "An idea"}], {}, 0.9, dict) == {"title": "Harbor"}
        assert services == ["local", "local"]

    def test_missing_key_is_explained(self, monkeypatch):
        monkeypatch.setattr(generator, "load_user_settings", lambda: UserSettings(text_provider="openrouter"))
        with pytest.raises(LivingStoryworldError, match="OpenRouter API key not found. Add it in Settings"):
            write_chapter(Path("unused"), world(), WorldState())


class TestModelChoice:
    @pytest.mark.parametrize(
        "model_id, chosen_for, provider, expected",
        [
            ("my-local-model", "ollama", "ollama", "my-local-model"),
            ("my-local-model", "ollama", "openrouter", ""),
            ("", "", "ollama", ""),
            # Saved before overrides recorded their provider.
            ("gemini-2.5-flash", "", "gemini", "gemini-2.5-flash"),
            ("gemini-2.5-flash", "", "ollama", ""),
            ("my-local-model", "", "ollama", "my-local-model"),
            ("my-local-model", "", "gemini", ""),
            # Chosen for a service the app no longer has. OpenRouter offers one of the two.
            ("openai/gpt-oss-120b", "groq", "openrouter", "openai/gpt-oss-120b"),
            ("zai-org/GLM-5.3-Flash", "together", "ollama", ""),
            # The default Groq model of 1.0.2, saved into every world made with it.
            ("llama-3.3-70b-versatile", "", "ollama", ""),
        ],
    )
    def test_world_model_applies_only_to_the_provider_it_was_chosen_for(self, model_id, chosen_for, provider, expected):
        assert world_model(world(text_model=model_id, text_provider=chosen_for), "text", provider) == expected

    def test_a_world_without_its_own_models_follows_settings(self):
        settings = UserSettings(
            text_provider="openai", default_text_model="gpt-5-mini", image_provider="horde", default_image_model="Deliberate"
        )
        assert resolve_text_model(world(), settings) == "gpt-5-mini"
        assert resolve_image_model(world(), settings) == "Deliberate"
        cfg = world(text_model="gpt-5.6-luna", text_provider="openai", image_model="Dreamshaper", image_provider="horde")
        assert resolve_text_model(cfg, settings) == "gpt-5.6-luna"
        assert resolve_image_model(cfg, settings) == "Dreamshaper"
        assert resolve_image_model(world(), UserSettings(image_provider="openai")) == "gpt-image-1-mini"

    @pytest.mark.parametrize("saved", ["flux-dev", "flux"])
    @pytest.mark.parametrize("provider, expected", [("openai", "gpt-image-1-mini"), ("comfyui", "workflow"), ("horde", "")])
    def test_worlds_from_older_versions_draw_with_the_service_in_settings(self, saved, provider, expected):
        assert resolve_image_model(world(image_model=saved), UserSettings(image_provider=provider)) == expected


class TestSaving:
    def test_generate_chapter_saves_prose_and_notes(self, model, tmp_path):
        model.replies = ["# The Lantern\n\nBryn climbed.", json.dumps(NOTES)]
        state = WorldState()
        chapter = generate_chapter(tmp_path, world(enable_choices=True), state)
        assert (tmp_path / "chapters" / chapter.filename).read_text(encoding="utf-8") == "# The Lantern\n\nBryn climbed."
        assert (chapter.number, chapter.title, chapter.summary) == (1, "The Lantern", "Bryn finds the lantern.")
        assert chapter.characters_in_scene == ["Bryn"]
        assert len(chapter.choices) == 3
        assert state.next_chapter == 2
        assert state.characters["bryn"].status == "At the pier with the lantern."
        assert state.locations["the-pier"].description == "Half of it is under water."

    def test_every_chapter_gets_a_file_of_its_own(self, tmp_path):
        """The first one may be the only copy, and a page may still show it after it was deleted."""
        drafts = [GeneratedChapterDraft(text, "One") for text in ("Rain.", "Snow.")]
        files = [persist_generated_chapter(tmp_path, WorldState(), draft, ChapterNotes(), 1).filename for draft in drafts]
        assert [(tmp_path / "chapters" / file).read_text() for file in files] == ["Rain.", "Snow."]
        assert all(file.startswith("chapter-0001-") for file in files)

    def test_a_chapter_is_kept_when_its_notes_fail(self, model, tmp_path):
        model.replies = ["# The Lantern\n\nBryn climbed.", "No.", "No."]
        state = WorldState()
        chapter = generate_chapter(tmp_path, world(), state)
        assert (chapter.title, chapter.summary) == ("The Lantern", None)
        assert [saved.number for saved in state.chapters] == [1]

    def test_context_before_the_chapter_is_kept_for_a_rewrite(self, tmp_path):
        state = WorldState()
        draft = GeneratedChapterDraft(markdown="Story", title="One")
        first = persist_generated_chapter(tmp_path, state, draft, ChapterNotes(characters=NOTES["characters"]), 1)
        second = persist_generated_chapter(tmp_path, state, draft, ChapterNotes(), 2)
        assert first.entity_context["characters"] == {}
        assert second.entity_context["characters"]["bryn"]["last_seen"] == 1
