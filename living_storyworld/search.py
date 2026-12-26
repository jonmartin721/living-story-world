"""Finds worlds, chapters, people, places and passages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional

from .generator import find_chapter_scene_path
from .storage import read_text
from .world import load_world

BEFORE, AFTER = 40, 80


@dataclass
class Hit:
    kind: str  # world, chapter, person, place or text
    slug: str
    world: str
    name: str
    chapter: Optional[int] = None
    picture: Optional[str] = None
    passage: Optional[str] = None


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
    wanted = wanted.casefold()
    scenes = {chapter.number: find_chapter_scene_path(dirs["base"], slug, chapter) for chapter in state.chapters}
    if wanted in cfg.title.casefold():
        yield Hit("world", slug, cfg.title, cfg.title, picture=next(filter(None, reversed(scenes.values())), None))
    for chapter in state.chapters:
        if wanted in chapter.title.casefold():
            yield Hit("chapter", slug, cfg.title, chapter.title, chapter.number, scenes[chapter.number])
    for person in state.characters.values():
        if wanted in person.name.casefold():
            portrait = f"/worlds/{slug}/media/portraits/{person.portrait}" if person.portrait else None
            yield Hit("person", slug, cfg.title, person.name, picture=portrait)
    for place in state.locations.values():
        if wanted in place.name.casefold():
            yield Hit("place", slug, cfg.title, place.name)
    for chapter in state.chapters:
        try:
            text = " ".join(read_text(dirs["chapters"] / chapter.filename).split())
        except (OSError, UnicodeDecodeError):
            continue
        start = text.casefold().find(wanted)
        if start >= 0:
            passage = _around(text, start, len(wanted))
            yield Hit("text", slug, cfg.title, chapter.title, chapter.number, scenes[chapter.number], passage)
