"""Writes chapters and saves them to a world."""

from __future__ import annotations

import json
import logging
import re
from functools import partial
from pathlib import Path
from typing import Callable, Optional, TypeVar
from uuid import uuid4

from .chapter_text import CLOSING_MARKS, WIDE_ENDING, ends_with_abbreviation, without_comments
from .corrections import bring_back
from .exceptions import GenerationStopped, LivingStoryworldError, describe_error, handle_api_error
from .memory import (
    SHORTEST_PART,
    UNSPACED,
    cuts_previous_chapter,
    known_people,
    known_places,
    people_of,
    prose,
    remember,
    shortened,
    story_so_far,
    without_middle,
    without_number,
)
from .models import (
    Chapter,
    ChapterNotes,
    Choice,
    GeneratedChapterDraft,
    WorldConfig,
    WorldState,
)
from .prompts import Revision, chapter_messages, expected_words, notes_messages, notes_schema, plan_messages
from .providers import get_text_provider
from .providers.catalog import IMAGE_PROVIDERS, OLD_TEXT_DEFAULTS, TEXT_PROVIDERS, default_model
from .providers.local import USUAL_CONTEXT_TOKENS
from .providers.text import Messages, TextGenerationResult, TextProvider, endless_reply
from .settings import UserSettings, get_api_key_for_provider, load_user_settings
from .storage import write_text

logger = logging.getLogger(__name__)

CHARACTERS_PER_TOKEN = 3.6
# Models take about a token for each of these, and about half of one for a letter of the other alphabets.
WHOLE_TOKENS = re.compile(f"[{UNSPACED}\uac00-\ud7a3]")
HALF_TOKENS = re.compile("[\u0370-\u0dff]")
PLAN_TOKENS = 550
# Without room for this many, there is no point in asking for a chapter.
SHORTEST_REPLY_TOKENS = 500
# With less of the story so far, the next chapter would not go on with it. A shorter plan is no help.
SHORTEST_STORY_TOKENS = 100
NOTES_TOKENS = 1200
# Room for the people and places in the notes, however long the chapter is.
KNOWN_CHARACTERS = 1500
# A model that repeats itself may never stop. Chapters can be three times as long as asked for.
LONGEST_REPLY = 40_000
LONGEST_CHAPTER = 8
# A shorter piece of a chapter is not worth keeping when the model breaks off.
SHORTEST_PIECE = 500
# A point can also be in a number.
SENTENCE_END = re.compile(rf"[.!?\u2026\u061f\u06d4\u0964][{CLOSING_MARKS}]*(?=\s|$)|{WIDE_ENDING}")
WRITING_TEMPERATURE = 1.0

OnText = Callable[[str], None]
T = TypeVar("T")


def model_providers(cfg: WorldConfig, kind: str) -> list[str]:
    """Providers that can use the world's own text or image model. Empty when none can."""
    model = getattr(cfg, f"{kind}_model")
    if not model:
        return []
    catalog = TEXT_PROVIDERS if kind == "text" else IMAGE_PROVIDERS
    providers = [name for name, entry in catalog.items() if any(item["id"] == model for item in entry["models"])]
    chosen_for = getattr(cfg, f"{kind}_provider")
    if chosen_for:
        return list(dict.fromkeys([chosen_for, *providers]))
    # Worlds saved before overrides recorded a provider. Most got their model from Settings, and
    # a text model no hosted service lists was running on a local server.
    if providers or kind == "image" or model in OLD_TEXT_DEFAULTS:
        return providers
    return ["ollama", "local"]


def world_model(cfg: WorldConfig, kind: str, provider: str) -> str:
    """The world's own text or image model, or "" when it belongs to another provider."""
    return getattr(cfg, f"{kind}_model") if provider in model_providers(cfg, kind) else ""


def resolve_text_model(cfg: Optional[WorldConfig], settings) -> str:
    """The model to write with, or "" to use whatever the provider has loaded."""
    override = world_model(cfg, "text", settings.text_provider) if cfg else ""
    return override or settings.default_text_model


def resolve_image_model(cfg: WorldConfig, settings) -> str:
    provider = settings.image_provider
    return world_model(cfg, "image", provider) or settings.default_image_model or default_model(provider, "image")


def _writing_provider(settings) -> TextProvider:
    name = settings.text_provider
    try:
        return get_text_provider(name, api_key=get_api_key_for_provider(name, settings), settings=settings)
    except Exception as exc:
        raise handle_api_error(exc, TEXT_PROVIDERS[name]["name"]) from exc


def ask(
    messages: Messages,
    temperature: float,
    cfg: Optional[WorldConfig] = None,
    *,
    settings: Optional[UserSettings] = None,
    provider: Optional[TextProvider] = None,
    schema: Optional[dict] = None,
    on_text: Optional[OnText] = None,
) -> TextGenerationResult:
    """Send messages to the writing provider chosen in Settings.

    A job that asks more than once passes the settings it began with. A story that is being written on this
    computer must not go to a hosted service because Settings changed in the meantime.
    """
    settings = settings or load_user_settings()
    provider = provider or _writing_provider(settings)
    try:
        result = provider.generate(
            messages,
            temperature=temperature,
            model=resolve_text_model(cfg, settings) or None,
            schema=schema,
            on_text=on_text,
        )
    except GenerationStopped:
        raise
    except Exception as exc:
        raise handle_api_error(exc, TEXT_PROVIDERS[settings.text_provider]["name"]) from exc
    logger.info("Used %s (%s), estimated cost in USD: %s", result.provider, result.model, result.estimated_cost)
    return result


def ask_for_json(
    messages: Messages,
    schema: dict,
    temperature: float,
    read: Callable[[dict], T],
    cfg: Optional[WorldConfig] = None,
    *,
    settings: Optional[UserSettings] = None,
    provider: Optional[TextProvider] = None,
    on_text: Optional[OnText] = None,
) -> T:
    """Return read(reply), asking a second time if the reply is not JSON or read() rejects it."""
    settings = settings or load_user_settings()
    for attempt in (1, 2):
        if on_text:
            on_text("")  # Nothing is asked once the reader has stopped it.
        follow = _up_to(LONGEST_REPLY, on_text)
        result = ask(
            messages, temperature, cfg, settings=settings, provider=provider, schema=schema, on_text=follow
        )
        reply = result.content
        try:
            # Models that cannot enforce a schema tend to wrap the object in a code fence or a remark.
            data = json.loads(reply[reply.find("{") : reply.rfind("}") + 1])
            # An escape for half an emoji is valid JSON but cannot be saved.
            data = json.loads(json.dumps(data, ensure_ascii=False).encode("utf-8", "ignore"))
            return read(data)
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Unusable JSON from the model on try %s: %s", attempt, exc)
    raise result.cut_off or LivingStoryworldError("The model did not reply in the format the app needs")


def _up_to(limit: int, on_text: Optional[OnText]) -> OnText:
    """on_text, but it ends a reply that is far too long."""

    def follow(text: str) -> None:
        if on_text:
            on_text(text)
        if len(text) > limit:
            raise endless_reply()

    return follow


def _tokens(text: str) -> float:
    """About how many tokens a model needs for a text."""
    whole, half = len(WHOLE_TOKENS.findall(text)), len(HALF_TOKENS.findall(text))
    return whole + half / 2 + (len(text) - whole - half) / CHARACTERS_PER_TOKEN


def _prompt_tokens(prompt: Messages) -> float:
    return sum(_tokens(message["content"]) for message in prompt)


def _characters(tokens: float, like: str) -> int:
    """About how many characters of a text such as like fit in a number of tokens."""
    return max(0, int(tokens * (len(like) / _tokens(like) if like else CHARACTERS_PER_TOKEN)))


def _fitting(cut: Callable[[int], str], size: int, tokens: float) -> str:
    """cut(size), or less of it if it takes more than tokens. Parts of a text can take more of them than the rest."""
    text = cut(size)
    while size and (taken := _tokens(text)) > tokens:
        size = int(size * min(0.9, max(0, tokens) / taken))
        text = cut(size)
    return text


def _reasoning_tokens(settings: UserSettings, context: int) -> int:
    local = settings.text_provider in {"local", "ollama"}
    return context // 4 if local and settings.local_reasoning_effort != "none" else 0


def write_chapter(
    base_dir: Path,
    cfg: WorldConfig,
    state: WorldState,
    *,
    chapter_length: str = "medium",
    focus: Optional[str] = None,
    revision: Optional[Revision] = None,
    settings: Optional[UserSettings] = None,
    on_text: Optional[OnText] = None,
) -> GeneratedChapterDraft:
    """Write the next chapter's prose, or a revision of the chapter that is already there."""
    settings = settings or load_user_settings()

    def prompt(story: str, plan: str = "") -> Messages:
        return chapter_messages(cfg, state, story, chapter_length, focus, settings.global_instructions, plan, revision)

    choice = state.chapters[-1].chosen if state.chapters else None
    wanted = [focus, choice and choice.text, choice and choice.description]
    if revision:
        wanted += [revision.chapter, revision.change]
    provider = _writing_provider(settings)
    ask_writer = partial(ask, temperature=WRITING_TEMPERATURE, cfg=cfg, settings=settings, provider=provider)
    context = provider.context_for(resolve_text_model(cfg, settings))
    words = expected_words(chapter_length, revision)
    # Without the story so far and the plan, which are made to fit in the rest.
    needed = _prompt_tokens(prompt("", plan="-"))
    least = needed + SHORTEST_REPLY_TOKENS + (SHORTEST_STORY_TOKENS if state.chapters else 0)
    if least > context:
        raise LivingStoryworldError(
            f"This needs a context size of more than {least:,.0f} tokens, and the model runs with {context:,}",
            help_text="Shorten the world's lore, notes and instructions, or give the model more context",
        )
    # Prose takes about 1.4 tokens per word, and models often write more than they are asked to.
    reply = min(int(words * 2.5), context // 2)
    chapters_dir = base_dir / "chapters"
    previous = prose(chapters_dir, state.chapters[-1]) if state.chapters else ""
    room = context - needed - reply - _reasoning_tokens(settings, context) - PLAN_TOKENS
    tell = partial(story_so_far, state, chapters_dir, "\n".join(filter(None, wanted)))
    story = _fitting(tell, _characters(room, like=previous), room)
    room = context - SHORTEST_REPLY_TOKENS - needed
    if _tokens(story) > room:
        # It has a few lines about the previous chapter even without room for them.
        story = f"{_fitting(partial(shortened, story.strip()), len(story), room)}\n\n"
    room -= _tokens(story)
    plan = ""
    if not revision and room > SHORTEST_STORY_TOKENS:
        # The plan is not shown, but writing it can be stopped.
        unseen = _up_to(LONGEST_REPLY, on_text and (lambda _: on_text("")))
        planning = plan_messages(cfg, state, story, focus, settings.global_instructions)
        whole = ask_writer(planning, on_text=unseen).content
        plan = _fitting(lambda size: whole[:size], len(whole), min(PLAN_TOKENS, room))
        unseen("")  # The chapter is not asked for once the reader has stopped it.

    written = ""

    def follow(text: str) -> None:
        nonlocal written
        written = text
        if on_text:
            on_text(text)

    model, problem = resolve_text_model(cfg, settings), None
    try:
        longest = words * 6 * LONGEST_CHAPTER
        result = ask_writer(prompt(story, plan), on_text=_up_to(longest, follow))
        written, model, problem = result.content, result.model, result.cut_off
    except LivingStoryworldError as exc:
        problem = exc
    draft = _read_chapter(written, state.next_chapter, model, cut_off=bool(problem))
    if problem:
        if draft is None or len(draft.markdown) < SHORTEST_PIECE:
            raise problem
        draft.warning = f"Chapter {state.next_chapter} ends early. {describe_error(problem, '')} Rewrite it to try again."
        return draft
    if draft is None:
        raise LivingStoryworldError("The model wrote a title but no chapter. Try again or choose another model")
    if cuts_previous_chapter(state, chapters_dir, story):
        if context < USUAL_CONTEXT_TOKENS:
            draft.warning = (
                f"The model runs with a context size of {context:,} tokens, so it could not read all of the "
                f"previous chapter. Give it {USUAL_CONTEXT_TOKENS:,} or more to keep the story consistent."
            )
        elif not revision and needed > context / 3:
            draft.warning = (
                "The lore, notes and instructions take up so much of the model's context size of "
                f"{context:,} tokens that it could not read all of the previous chapter. Shorten them, or give the "
                "model more context."
            )
    return draft


def _notes_request(
    cfg: WorldConfig, state: WorldState, markdown: str, settings: UserSettings, context: int
) -> Messages:
    """A request for notes that leaves the model enough room to answer.

    A chapter that is too long for the model loses its middle, because the choices depend on its ending.
    """

    def known(limit: int) -> tuple[str, str]:
        places = known_places(state, markdown, limit // 4)
        return known_people(state, markdown, limit - len(places)), places

    room = context - NOTES_TOKENS - _prompt_tokens(notes_messages(cfg, "-", "-", "-"))
    people, places = known(KNOWN_CHARACTERS)
    # They can be in another alphabet than the chapter, which gets most of a small context.
    least = min(KNOWN_CHARACTERS, _characters(room / 4, like=people + places))
    people, places = known(least)
    left = room - _tokens(people + places)
    chapter = _fitting(partial(without_middle, markdown), _characters(left, like=markdown), left)
    if len(chapter) < min(len(markdown), SHORTEST_PART):
        raise LivingStoryworldError(
            f"The model's context size of {context:,} tokens is too small to read the chapter again",
            help_text=f"Give it {USUAL_CONTEXT_TOKENS:,} or more",
        )
    room -= _tokens(chapter) + _reasoning_tokens(settings, context)
    more = known(max(least, _characters(room, like=people + places)))
    if _tokens("".join(more)) <= room:
        people, places = more
    return notes_messages(cfg, chapter, people, places)


def take_notes(
    cfg: WorldConfig,
    state: WorldState,
    markdown: str,
    *,
    settings: Optional[UserSettings] = None,
    on_text: Optional[OnText] = None,
) -> ChapterNotes:
    """Read a finished chapter for what later chapters, the reader's choices and the illustration need.

    Notes without a summary or choices are asked for again, but kept if the second try is no better.
    """
    settings = settings or load_user_settings()
    provider = _writing_provider(settings)
    context = provider.context_for(resolve_text_model(cfg, settings))
    incomplete = None

    def read(data: dict) -> ChapterNotes:
        nonlocal incomplete
        notes = ChapterNotes(
            summary=_text(data.get("summary")),
            image_prompt=_text(data.get("image_prompt")) or None,
            characters=_entries(data.get("characters"), "name"),
            locations=_entries(data.get("locations"), "name"),
        )
        options = _entries(data.get("choices"), "text") if cfg.enable_choices else []
        if len(options) > 1:
            notes.choices = [
                Choice(id=f"choice-{number}", text=entry["text"], description=entry.get("description"))
                for number, entry in enumerate(options, 1)
            ]
        if not notes.summary or (cfg.enable_choices and not notes.choices):
            incomplete = notes
            raise ValueError("The summary or the choices are missing")
        return notes

    try:
        return ask_for_json(
            _notes_request(cfg, state, markdown, settings, context),
            notes_schema(cfg.enable_choices),
            0.3,
            read,
            cfg,
            settings=settings,
            provider=provider,
            on_text=on_text,
        )
    except LivingStoryworldError:
        if incomplete is None:
            raise
        return incomplete


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _entries(value, required: str) -> list[dict[str, str]]:
    """The objects in a list that have text under the required key."""
    entries = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            entry = {key: text.strip() for key, text in item.items() if isinstance(text, str)}
            if entry.get(required):
                entries.append(entry)
    return entries


def _read_chapter(text: str, number: int, model: str, *, cut_off: bool) -> Optional[GeneratedChapterDraft]:
    """The chapter in a reply, or None if there is no more than a title.

    One that was cut off ends with its last full sentence.
    """
    text = without_comments(text).strip()
    fence = re.fullmatch(r"```\w*\n(.*?)(?:\n?```)?", text, flags=re.DOTALL)
    text = fence.group(1).strip() if fence else text
    # Some models put a remark such as "Here is the chapter:" before the title.
    text = re.sub(r"\A[^\n#]{1,200}\n+(?=#{1,3} )", "", text)
    first, _, rest = text.partition("\n")
    heading = re.fullmatch(r"#{1,3}\s+(.+?)\s*#*|\*\*(.+?)\*\*", first.strip())
    title = f"Chapter {number}"
    if heading:
        text = rest.strip()
        named = (heading.group(1) or heading.group(2)).strip("*_ ")
        title = without_number(named) or title
    # A countdown such as "10. 9. 8." would become a list in a list.
    text = re.sub(r"^(\d+)([.)])(?= +\d+[.)])", r"\1\\\2", text, flags=re.MULTILINE)
    if "\n\n" not in text:
        text = re.sub(r"\n+", "\n\n", text)  # Markdown would join these into one paragraph.
    if cut_off:
        ends = [match.end() for match in SENTENCE_END.finditer(text)]
        text = next((text[:end] for end in reversed(ends) if not ends_with_abbreviation(text[:end])), text)
    return GeneratedChapterDraft(f"# {title}\n\n{text}" if heading else text, title, model or None) if text else None


def cut_short(cfg: WorldConfig, state: WorldState, text: str, settings: UserSettings) -> Optional[GeneratedChapterDraft]:
    """A chapter from what the model wrote before it was stopped, or None if it had not begun."""
    return _read_chapter(text, state.next_chapter, resolve_text_model(cfg, settings), cut_off=True)


class ChapterNotSavedError(LivingStoryworldError):
    """The chapter comes along, so that the reader can still copy it."""

    def __init__(self, number: int, reason: OSError, chapter: str, file: Optional[Path] = None) -> None:
        super().__init__(
            f"Chapter {number} could not be saved: {reason.strerror or reason}",
            help_text=f"Its text is in {file}" if file else None,
        )
        self.chapter = chapter


def persist_generated_chapter(
    base_dir: Path,
    state: WorldState,
    draft: GeneratedChapterDraft,
    notes: ChapterNotes,
    chapter_number: int,
) -> Chapter:
    entity_context = state.entities()
    remember(state, notes, chapter_number)
    bring_back(state, entity_context, chapter_number)

    chapters_dir = base_dir / "chapters"
    # Every chapter and version has a name of its own, which tells them apart on a page that is out of date.
    # It also never replaces the only copy of a chapter whose world.json could not be saved.
    filename = f"chapter-{chapter_number:04d}-{uuid4().hex[:12]}.md"
    try:
        chapters_dir.mkdir(exist_ok=True)
        write_text(chapters_dir / filename, draft.markdown)
    except OSError as exc:
        raise ChapterNotSavedError(chapter_number, exc, draft.markdown) from exc

    chapter = Chapter(
        number=chapter_number,
        title=draft.title,
        filename=filename,
        summary=notes.summary,
        image_prompt=notes.image_prompt,
        characters_in_scene=[entry["name"] for entry in notes.characters],
        choices=list(notes.choices),
        text_model_used=draft.text_model_used,
        entity_context=entity_context,
        scene_filename="",
    )
    state.chapters.append(chapter)
    state.next_chapter = max(state.next_chapter, chapter_number + 1)
    return chapter


def generate_chapter(
    base_dir: Path,
    cfg: WorldConfig,
    state: WorldState,
    chapter_length: str = "medium",
    focus: Optional[str] = None,
    settings: Optional[UserSettings] = None,
) -> Chapter:
    settings = settings or load_user_settings()
    draft = write_chapter(base_dir, cfg, state, chapter_length=chapter_length, focus=focus, settings=settings)
    if draft.warning:
        logger.warning(draft.warning)
    try:
        notes = take_notes(cfg, state, draft.markdown, settings=settings)
    except LivingStoryworldError as exc:
        logger.warning("The chapter has no summary, character updates or choices: %s", exc.user_message)
        notes = ChapterNotes()
    return persist_generated_chapter(base_dir, state, draft, notes, state.next_chapter)


def find_chapter_scene_path(base_dir: Path, slug: str, chapter: Chapter) -> Optional[str]:
    if chapter.scene_filename is not None:
        return f"/worlds/{slug}/media/scenes/{chapter.scene_filename}" if chapter.scene_filename else None
    return find_latest_scene_path(base_dir, slug, chapter.number)


def find_latest_scene_path(
    base_dir: Path, slug: str, chapter_number: int
) -> Optional[str]:
    scenes_dir = base_dir / "media" / "scenes"
    if not scenes_dir.exists():
        return None
    pattern = f"scene-{chapter_number:04d}-*.png"
    scene_files = sorted(
        scenes_dir.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True
    )
    if not scene_files:
        return None
    return f"/worlds/{slug}/media/scenes/{scene_files[0].name}"


def serialize_chapter_response(slug: str, chapter: Chapter, state: WorldState, *, scene: Optional[str] = None) -> dict:
    return {
        "number": chapter.number,
        "title": chapter.title,
        "filename": chapter.filename,
        "summary": chapter.summary,
        "scene_prompt": chapter.scene_prompt,
        "image_prompt": chapter.image_prompt,
        "characters_in_scene": [person.name for person in people_of(chapter, state)],
        "choices": [choice.to_dict() for choice in chapter.choices],
        "selected_choice_id": chapter.selected_choice_id,
        "own_choice": chapter.own_choice,
        "version": chapter.version,
        "version_count": len(chapter.other_versions) + 1,
        "generated_at": chapter.generated_at,
        "text_model_used": chapter.text_model_used,
        "image_model_used": chapter.image_model_used,
        "scene": scene,
        "has_previous_scene": bool(chapter.previous_scene),
    }
