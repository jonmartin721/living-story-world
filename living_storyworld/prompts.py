"""What the model is asked: first for a chapter's prose, then for notes about it."""

from __future__ import annotations

import json
import random
from typing import Optional

from .models import Choice, WorldConfig, WorldState
from .presets import DEFAULT_PRESET, PRESETS, Preset

CHAPTER_WORDS = {"short": 500, "medium": 1000, "long": 2000}
# Models keep to a number of scenes and paragraphs far better than to a word count.
CHAPTER_SHAPE = {
    "short": "one short scene of 4 to 6 paragraphs",
    "medium": "one scene of 8 to 11 paragraphs",
    "long": "two scenes, 16 to 22 paragraphs in all",
}
CHOICE_COUNT = 3

MATURITY = {
    "general": "Write for all ages. Keep themes and language family friendly.",
    "teen": "Write for young adults, with tension, conflict and emotional depth to match.",
    "mature": "Write for adults, with realistic situations, authentic language and complex emotions.",
    "explicit": "Write unrestricted adult fiction. Portray mature themes directly wherever the story calls for them.",
}

WRITER = """\
You are a novelist writing a serialized story one chapter at a time. Reply with the chapter itself and nothing else: no notes, no summary, no comments on the writing.

- Keep the story moving. Characters act, travel and decide.
- Use plain, exact sentences. Name the thing and say what it does. One comparison in the whole chapter is plenty.
- Put two or more people in a scene who want different things, and let them talk.
- Show a feeling through what someone does or says, and trust the reader to understand it without a comment.
- Pick odd, specific details that belong only to this place and these people.
- Use full stops and commas instead of dashes. Finish paragraphs on an action or a line of speech.
- Now and then something is funny, petty or goes wrong in a small way.
- Stay true to what has happened: who has met whom, where people are and what they know.
- Characters have flaws, mixed motives and things they hide. Not everyone is redeemed.
- Give new characters distinctive names that fit the world. Never use Elara, Lyra, Aria, Kira, Zara, Seraphina, Theron, Kael, Alaric, Aiden, Eira, Orion, Maren or Voss."""

FIRST_CHAPTER = (
    "This is the first chapter. Open on one character in the middle of a specific situation and show who they are "
    "through what they do. Raise one clear question or threat that can carry the next few chapters. Let the world "
    "show through the scene instead of explaining it."
)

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


def readers_choice(state: WorldState) -> Optional[Choice]:
    if not state.chapters:
        return None
    latest = state.chapters[-1]
    return next((choice for choice in latest.choices if choice.id == latest.selected_choice_id), None)


def chapter_messages(
    cfg: WorldConfig,
    state: WorldState,
    story_so_far: str,
    chapter_length: str = "medium",
    focus: Optional[str] = None,
    global_instructions: Optional[str] = None,
) -> list[dict[str, str]]:
    preset = preset_for(cfg)
    system = [WRITER, preset.system_directives, MATURITY.get(cfg.maturity_level, MATURITY["general"])]
    system += [text for text in (global_instructions, cfg.world_instructions) if text]

    task = [FIRST_CHAPTER if not state.chapters else (
        "Continue from the moment the previous chapter ended, without retelling it. Bring in a new complication or "
        "reveal something new, and do not repeat a place or a beat from recent chapters."
    )]
    task.append(preset.text_instructions)
    task.append(
        "End at the moment the main character has to decide what to do next. Do not make the decision."
        if cfg.enable_choices
        else "End on a strong closing beat."
    )
    task.append(
        "Start with the chapter's title on its own line, written as `# Title` without a chapter number. "
        f"Then write {CHAPTER_SHAPE.get(chapter_length, CHAPTER_SHAPE['medium'])}, about "
        f"{target_words(chapter_length):,} words, and stop. Someone else is there from the first paragraphs on, and about half "
        "of the lines are people talking to each other. Keep to this length even if earlier chapters were longer."
    )

    # Left alone, a model gives the main character of nearly every world the same name.
    first, *others = random.Random(f"{cfg.slug} {state.next_chapter}").sample("ABCDEFGHIJLMNOPRSTVW", 5)
    task.append(
        f"Anyone new who has no name yet gets one that fits this world. The first starts with {first}, "
        f"the next ones with {', '.join(others)}."
    )

    choice = readers_choice(state)
    decision = None
    if choice:
        decision = f"{choice.text}\n{choice.description or ''}".strip()
        decision += "\nThis chapter begins with that decision and follows its consequences."
    user = "".join(
        [
            section("World", f"{cfg.title}\n{cfg.theme}"),
            section("Lore", cfg.memory),
            story_so_far,
            section("Author's note", cfg.authors_note),
            section("What the reader chose to happen next", decision),
            section("Focus for this chapter", focus),
            section(f"Write chapter {state.next_chapter}", "\n\n".join(task)),
        ]
    )
    return [{"role": "system", "content": "\n\n".join(system)}, {"role": "user", "content": user.strip()}]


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
            "of the chapter. text is the action, in at most 12 words. description says what it could lead to or cost, "
            "in one sentence. None of them ends the story."
        )
    shape = json.dumps(_example(notes_schema(cfg.enable_choices)))
    user = "".join(
        [
            section(
                "Characters already in the notes",
                "\n".join(f"- {item.name}" + (f". Looks: {item.looks}" if item.looks else "") for item in state.characters.values()),
            ),
            section("Places already in the notes", ", ".join(item.name for item in state.locations.values())),
            section("Chapter", markdown),
            section("Fill in this JSON object", f"{shape}\n\n" + "\n".join(f"- {field}" for field in fields)),
        ]
    )
    return [{"role": "system", "content": NOTE_TAKER}, {"role": "user", "content": user.strip()}]
