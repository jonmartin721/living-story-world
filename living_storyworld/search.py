"""Finds worlds, chapters, people, places and passages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional

from .chapter_text import paragraphs
from .generator import find_chapter_scene_path
from .memory import people_of
from .storage import read_text
from .world import load_world

BEFORE, AFTER = 40, 80


@dataclass
class Hit:
    kind: str  # world, chapter, person, place or text
    slug: str
    world: str
    name: str
    chapter: Optional[int] = None  # For a person, the first one they are in
    picture: Optional[str] = None
    passage: Optional[str] = None
    id: Optional[str] = None  # Of a person or place


def _comparable(text: str) -> str:
    """The text without a difference between upper and lower case or straight and curly quotes."""
    return text.casefold().translate(str.maketrans("\u2018\u2019\u201c\u201d", "''\"\""))


def _around(text: str, start: int, length: int) -> str:
    """The passage around a match, cut at whole words."""
    first, last = max(0, start - BEFORE), start + length + AFTER
    passage = text[first:last]
    if first:
        passage = passage.partition(" ")[2] or passage
    if last < len(text):
        passage = passage.rpartition(" ")[0] or passage
    return passage


def search_world(slug: str, wanted: str) -> Iterator[Hit]:
    """Everything in a world with the wanted text in it, the names before the passages."""
    cfg, state, dirs = load_world(slug)
    wanted = _comparable(wanted)
    scenes = {chapter.number: find_chapter_scene_path(dirs["base"], slug, chapter) for chapter in state.chapters}
    if wanted in _comparable(cfg.title):
        yield Hit("world", slug, cfg.title, cfg.title, picture=next(filter(None, reversed(scenes.values())), None))
    for chapter in state.chapters:
        if wanted in _comparable(chapter.title):
            yield Hit("chapter", slug, cfg.title, chapter.title, chapter.number, scenes[chapter.number])
    first_seen: dict[str, int] = {}
    for chapter in state.chapters:
        for person in people_of(chapter, state):
            first_seen.setdefault(person.id, chapter.number)
    for person in state.characters.values():
        if wanted in _comparable(person.name):
            portrait = f"/worlds/{slug}/media/portraits/{person.portrait}" if person.portrait else None
            yield Hit("person", slug, cfg.title, person.name, first_seen.get(person.id), portrait, id=person.id)
    for place in state.locations.values():
        if wanted in _comparable(place.name):
            yield Hit("place", slug, cfg.title, place.name, id=place.id)
    for chapter in state.chapters:
        try:
            text = " ".join(paragraphs(read_text(dirs["chapters"] / chapter.filename)))
        except (OSError, UnicodeDecodeError):
            continue
        start = _comparable(text).find(wanted)
        if start >= 0:
            passage = _around(text, start, len(wanted))
            yield Hit("text", slug, cfg.title, chapter.title, chapter.number, scenes[chapter.number], passage)
