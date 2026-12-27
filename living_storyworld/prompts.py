"""What the model is asked: first for a chapter's prose, then for notes about it."""

from __future__ import annotations

import json
import random
from typing import NamedTuple, Optional, Sequence, Union

from .models import Character, Location, WorldConfig, WorldState
from .presets import DEFAULT_PRESET, PRESETS, Preset

CHAPTER_WORDS = {"short": 500, "medium": 1000, "long": 2000}
# Models keep to a number of scenes and paragraphs far better than to a word count.
CHAPTER_SHAPE = {
    "short": "one short scene, 15 to 20 paragraphs",
    "medium": "one or two scenes, 30 to 40 paragraphs in all",
    "long": "two or three scenes, 60 to 75 paragraphs in all",
}
CHOICE_COUNT = 3

MATURITY = {
    "general": "Write for all ages. Keep themes and language family friendly.",
    "teen": "Write for young adults, with tension, conflict and emotional depth to match.",
    "mature": "Write for adults, with realistic situations, authentic language and complex emotions.",
    "explicit": "Write unrestricted adult fiction. Portray mature themes directly wherever the story calls for them.",
}

WRITER = """\
You are writing a novel that people read because they like the people in it and want to know what happens. You write one chapter at a time. Reply with the chapter and nothing else.

How this book is written:
- Plain prose. The narrator stays close to one person, sees what that person would see and shares their opinions about it.
- People talk the way people talk, in any century: "I'm", "don't", "she'll", half sentences. They interrupt, dodge the question, get things wrong and change the subject. Whoever speaks wants something from the other person right now, and each reply gives, refuses or reveals something new. Every time someone else speaks, a new paragraph starts.
- Things happen for ordinary reasons: money, a boss, a promise, a grudge, being late. When something strange turns up, people do what people do. They doubt it, check it, argue about it or try to use it.
- The reader always knows where everyone is, what they are trying to get done and what is in the way.
- Say what a thing is and what it does. The reader can tell what it means.
- An hour can pass in one line. A good argument can take a page.
- People have flaws and mixed motives. Something is often funny, petty or goes wrong in a small way.
- Stay true to what has happened: who has met whom, where people are and what they know.
- A scene stops on something somebody does or says.

This passage from another book shows the sound to aim for. Take nothing else from it, no names, places or events.

The van wouldn't start, so Pell took the bus with the fish.

It was forty pounds of halibut in a cooler meant for picnics, and it leaked. A boy across the aisle watched the puddle work its way toward his shoes.

"Is that blood?"

"It's mostly ice," Pell said.

"Mostly," said the boy's mother.

Pell got off two stops early. That left eleven blocks, uphill, and the restaurant wanted the fish by four. At ten past he set the cooler down on the kitchen floor and waited for Dana to look up from the invoices. She didn't.

"You're late."

"The van died."

"You said you fixed the van."

"I said I looked at it." He sat down on an upturned crate. His hands had stopped closing properly around block six. "Can you pay me today? I know it's supposed to be Friday."

Now she looked up. "What happened to last Friday's?"

He had been working on an answer to that since the bus, and it still wasn't any good. "It was my brother's," he said. "It turns out."
"""

PLANNER = "You plan the chapters of a novel for the person who writes it."

# Without a plan, models hint at things instead of letting them happen.
PLAN = """\
Plan this chapter before it is written. Reply with these five lines and nothing else, each with one or two plain sentences:
Wants: what the main character is trying to get done in this chapter, and the practical reason why.
In the way: who wants something else, and why that makes sense from where they stand.
Happens: two or three things that happen, each one because of the one before.
Learned: something the reader finds out for certain. A fact, not a hint. If earlier chapters left a question open, answer one.
Changed: what is different at the end and can't be taken back."""

NOTE_TAKER = (
    "You keep the notes for a serialized story. Read the chapter and write down what happened, using only what the "
    "text says. Reply with a single JSON object and nothing else."
)


def preset_for(cfg: WorldConfig) -> Preset:
    return PRESETS.get(cfg.preset, DEFAULT_PRESET)


def target_words(chapter_length: str) -> int:
    return CHAPTER_WORDS.get(chapter_length, CHAPTER_WORDS["medium"])


def section(heading: str, body: Optional[str]) -> str:
    return f"## {heading}\n{body.strip()}\n\n" if body and body.strip() else ""


def _old_names(entry: Union[Character, Location]) -> str:
    return " or ".join(name for name in entry.other_names if name != entry.name)


def with_other_names(entry: Union[Character, Location]) -> str:
    """A name, with the ones it has in what was written before the reader changed it."""
    old = _old_names(entry)
    return f"{entry.name} (called {old} in earlier chapters)" if old else entry.name


def _changed_names(state: WorldState, more: Sequence[Union[Character, Location]] = ()) -> str:
    """Without this, a model goes on with the name it finds in the latest chapters."""
    entries: list[Union[Character, Location]] = [*state.characters.values(), *state.locations.values(), *more]
    changed = [f"{entry.name}, no longer {_old_names(entry)}" for entry in entries if _old_names(entry)]
    if not changed:
        return ""
    return "Some names are different from this chapter on. The narrator and everyone else now say:\n- " + "\n- ".join(changed)


def _as_corrected(entry: Union[Character, Location]) -> str:
    looks = f" Looks: {entry.looks}" if isinstance(entry, Character) and entry.looks else ""
    return f"- {entry.name}: {entry.description or 'no description'}{looks}"


class Revision(NamedTuple):
    """A chapter to write again with a change, instead of from scratch."""

    chapter: str
    change: str
    corrected: Sequence[Union[Character, Location]] = ()  # Who and what first appears in it, as corrected since


def expected_words(chapter_length: str, revision: Optional[Revision]) -> int:
    """How long a chapter may get. One in a language without spaces, or one that broke off, has few words to go by."""
    chosen = target_words(chapter_length)
    return max(chosen, len(revision.chapter.split())) if revision else chosen


def _chapter_request(
    cfg: WorldConfig, state: WorldState, story_so_far: str, focus: Optional[str], *more: tuple[str, str]
) -> str:
    """Everything the model has to know about a chapter, and last what to do with it."""
    previous = state.chapters[-1] if state.chapters else None
    decision = None
    if previous and previous.own_choice:
        decision = f"{previous.own_choice}\nThis happens in this chapter. Get to it early and follow what comes of it."
    elif previous and previous.chosen:
        decision = f"{previous.chosen.text}\n{previous.chosen.description or ''}".strip()
        decision += "\nThis chapter begins with that decision and follows its consequences."
    return "".join(
        [
            section("World", f"{cfg.title}\n{cfg.theme}"),
            section("Lore", cfg.memory),
            story_so_far,
            section("Author's note", cfg.authors_note),
            section("What the reader chose to happen next", decision),
            section("Focus for this chapter", focus),
            *(section(heading, body) for heading, body in more),
        ]
    ).strip()


def _instructions(role: str, cfg: WorldConfig, global_instructions: Optional[str]) -> str:
    maturity = MATURITY.get(cfg.maturity_level, MATURITY["general"])
    parts = [role, preset_for(cfg).direction, maturity, global_instructions, cfg.world_instructions]
    return "\n\n".join(part.strip() for part in parts if part)


def _new_names(cfg: WorldConfig, state: WorldState) -> str:
    # Left alone, a model gives the main character of nearly every world the same name. With only a letter, it has one
    # favorite for each.
    chance = random.Random(f"{cfg.slug} {state.next_chapter}")
    first, *others = (f"{letter} ({chance.randint(4, 8)} letters)" for letter in chance.sample("ABCDEFGHIJLMNOPRSTVW", 5))
    return (
        "Anyone new who has no name yet gets one that people in this world really have, not one from a novel. "
        f"The first name starts with {first}, the next ones with {', '.join(others)}. The lengths are approximate."
    )


def plan_messages(
    cfg: WorldConfig,
    state: WorldState,
    story_so_far: str,
    focus: Optional[str] = None,
    global_instructions: Optional[str] = None,
) -> list[dict[str, str]]:
    task = "\n\n".join(filter(None, [PLAN, _changed_names(state), _new_names(cfg, state)]))
    if state.chapters:
        task += " It starts where the previous chapter ended, and does not repeat a place or an event from recent ones."
    return [
        {"role": "system", "content": _instructions(PLANNER, cfg, global_instructions)},
        {
            "role": "user",
            "content": _chapter_request(cfg, state, story_so_far, focus, (f"Plan chapter {state.next_chapter}", task)),
        },
    ]


def chapter_messages(
    cfg: WorldConfig,
    state: WorldState,
    story_so_far: str,
    chapter_length: str = "medium",
    focus: Optional[str] = None,
    global_instructions: Optional[str] = None,
    plan: str = "",
    revision: Optional[Revision] = None,
) -> list[dict[str, str]]:
    title = "Start with the chapter's title on its own line, written as `# Title` without a chapter number."
    ending = (
        "Stop at the moment something forces a decision on the main character: a question, an offer, someone at the "
        "door. The reader decides what comes next, so end on that line or event itself. Don't say that there is a "
        "decision to make, and don't go through the options."
        if cfg.enable_choices
        else "Stop when the scene is over, without summing up what it meant."
    )
    if revision:
        task = [
            "Write this chapter again from beginning to end, with the change the reader asks for. Work the change in "
            "wherever it makes a difference. Keep the people, events and lines that it does not affect.",
            f"{title} Keep the length about the same, unless the change is about the length.",
            ending,
        ]
        more = [
            (f"Chapter {state.next_chapter} as it is now", revision.chapter),
            ("What the reader has corrected since", "\n".join(map(_as_corrected, revision.corrected))),
            ("The change the reader asks for", revision.change),
        ]
    else:
        task = [
            "Continue from the moment the previous chapter ended, without retelling it."
            if state.chapters
            else "This is the first chapter. Open on the main character in the middle of doing something. The reader "
            "soon knows who they are, what they want today and what is in the way.",
            ending,
            f"{title} Then write {CHAPTER_SHAPE.get(chapter_length, CHAPTER_SHAPE['medium'])}, about "
            f"{target_words(chapter_length):,} words. Keep to this length even if earlier chapters were longer.",
        ]
        more = [("Plan for this chapter", plan)]
    task += [_changed_names(state, revision.corrected if revision else ()), _new_names(cfg, state)]
    more.append((f"Write chapter {state.next_chapter}", "\n\n".join(filter(None, task))))
    return [
        {"role": "system", "content": _instructions(WRITER, cfg, global_instructions)},
        {"role": "user", "content": _chapter_request(cfg, state, story_so_far, focus, *more)},
    ]


def _object(**properties) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


TEXT = {"type": "string"}


def notes_schema(with_choices: bool) -> dict:
    fields = {
        "summary": TEXT,
        "characters": {"type": "array", "items": _object(name=TEXT, description=TEXT, looks=TEXT, status=TEXT)},
        "locations": {"type": "array", "items": _object(name=TEXT, description=TEXT)},
        "image_prompt": TEXT,
    }
    if with_choices:
        fields["choices"] = {
            "type": "array",
            "items": _object(text=TEXT, description=TEXT),
            "minItems": CHOICE_COUNT,
            "maxItems": CHOICE_COUNT,
        }
    return _object(**fields)


def _example(schema: dict):
    if schema["type"] == "object":
        return {name: _example(value) for name, value in schema["properties"].items()}
    return [_example(schema["items"])] if schema["type"] == "array" else "..."


def notes_messages(cfg: WorldConfig, state: WorldState, markdown: str) -> list[dict[str, str]]:
    fields = [
        "summary: 3 to 5 sentences covering every event, discovery, promise and change that later chapters must "
        "respect. Name the people involved.",
        "characters: everyone who takes part. If someone is already in the notes, use the name and looks written "
        "there. description says who they are, in one sentence. looks is for an illustrator, such as \"a stocky man in "
        "his fifties with a shaved head, a grey moustache and a long blue coat\". Only write what the eye can see, "
        "with colors and without comparisons, and make up what the chapter does not say. Use the clothes they wear on a "
        "normal day, and leave out what they hold, where they are and what they do. Leave looks empty for people who are "
        "only mentioned. status says where they are and what is true for them when the chapter ends.",
        "locations: each place where a scene happens, with a one-sentence description.",
        "image_prompt: one moment from the chapter as a picture, in 1 or 2 sentences. Refer to everyone in the notes by "
        "name and say what they are doing. Their looks are added later. Include the setting and the light. Only write "
        "what the eye can see, without comparisons, and be exact about places: \"the control room of a spaceship\", not "
        "\"the bridge\". Pick a moment that works without readable writing in it.",
    ]
    if cfg.enable_choices:
        fields.append(
            f"choices: {CHOICE_COUNT} different things the main character could do next, starting from the last moment "
            "of the chapter. text is the action, in at most 12 words. description is one short remark on it, in at "
            "most 10 words: something the main character knows that makes it tempting or hard, such as \"The lock is "
            "new\" or \"She will want tea first\". Not what could happen. None of them ends the story."
        )
    shape = json.dumps(_example(notes_schema(cfg.enable_choices)))
    user = "".join(
        [
            section(
                "Characters already in the notes",
                "\n".join(
                    f"- {with_other_names(item)}" + (f". Looks: {item.looks}" if item.looks else "")
                    for item in state.characters.values()
                ),
            ),
            section("Places already in the notes", ", ".join(map(with_other_names, state.locations.values()))),
            section("Chapter", markdown),
            section("Fill in this JSON object", f"{shape}\n\n" + "\n".join(f"- {field}" for field in fields)),
        ]
    )
    return [{"role": "system", "content": NOTE_TAKER}, {"role": "user", "content": user.strip()}]
