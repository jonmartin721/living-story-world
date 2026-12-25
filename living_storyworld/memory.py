"""What the story remembers between chapters."""

from __future__ import annotations

import re

from .models import ChapterNotes, Character, Location, WorldState
from .storage import slugify


def _words(text: str) -> list[str]:
    return [word for word in re.findall(r"\w+", text.casefold()) if word not in {"a", "an", "the"}]


def _known(entries: dict, name: str, *, partial: bool):
    """The entry already kept under a name. partial also accepts a missing surname or title."""
    words = set(_words(name))
    exact = [entry for entry in entries.values() if set(_words(entry.name)) == words]
    if exact or not partial:
        return exact[0] if exact else None
    similar = [entry for entry in entries.values() if words < set(_words(entry.name)) or set(_words(entry.name)) < words]
    return similar[0] if len(similar) == 1 else None


def _new_id(entries: dict, name: str) -> str:
    base = slugify(name[:80])
    number, entry_id = 2, base
    while entry_id in entries:
        entry_id, number = f"{base}-{number}", number + 1
    return entry_id


def remember(state: WorldState, notes: ChapterNotes, chapter_number: int) -> None:
    """Add a chapter's people and places. Descriptions stay fixed; a person's status moves on."""
    for entry in notes.characters:
        person = _known(state.characters, entry["name"], partial=True)
        if person is None:
            person = Character(id=_new_id(state.characters, entry["name"]), name=entry["name"])
            state.characters[person.id] = person
        person.description = person.description or entry.get("description") or None
        person.status = entry.get("status") or person.status
        person.last_seen = chapter_number
    for entry in notes.locations:
        place = _known(state.locations, entry["name"], partial=False)
        if place is None:
            place = Location(id=_new_id(state.locations, entry["name"]), name=entry["name"])
            state.locations[place.id] = place
        place.description = place.description or entry.get("description") or None
