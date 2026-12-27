"""Corrections by the reader to what the story remembers.

The people and places are also stored as they were before each chapter and after its other versions.
A correction is made there too, or the mistake would be back once a chapter is rewritten or deleted.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable, Iterator, Literal, Optional, Union

from .memory import find_entry, renaming
from .models import Chapter, Character, Location, WorldState

Kind = Literal["characters", "locations"]
Entry = Union[Character, Location]
Entries = dict[str, Entry]


class NameTakenError(ValueError):
    def __init__(self, name: str) -> None:
        super().__init__(f"The name {name} is already taken. Choose another one, or join the two.")


def correct(state: WorldState, kind: Kind, entry_id: str, changes: dict[str, Optional[str]], join: bool = False) -> None:
    """Change a person or place. A new name also goes into the summaries and the notes about others.

    With join, a name that is already taken makes the two one. The one that had it keeps its
    details, apart from those in changes, and gets the ones it has none of.
    """
    old = replace(getattr(state, kind)[entry_id])
    changes = {field: value for field, value in changes.items() if value != getattr(old, field)}
    name = changes.pop("name", None)
    taken = name and _other(getattr(state, kind), entry_id, name)
    if taken:
        name = taken.name
        if not join:
            raise NameTakenError(name)

    def edit(memory: WorldState, chapters: list[Chapter], key: str) -> Optional[Entry]:
        entries = getattr(memory, kind)
        entry = entries[key]
        other = _other(entries, key, name) if name else None
        changed = {field: value for field, value in changes.items() if _is_same(entry, old, field)}
        if name:
            _rename(memory, chapters, entry, name)
        for field, value in changed.items():
            setattr(entry, field, value)
        if other is None:
            return entry
        _join(other, entry, changed)
        del entries[key]
        return other

    _everywhere(state, kind, entry_id, edit)


def forget(state: WorldState, kind: Kind, entry_id: str) -> None:
    """Remove a person or place."""

    def edit(memory: WorldState, chapters: list[Chapter], key: str) -> None:
        del getattr(memory, kind)[key]

    _everywhere(state, kind, entry_id, edit)


def _other(entries: Entries, key: str, name: str) -> Optional[Entry]:
    """Whoever else has the name."""
    return find_entry({other: entry for other, entry in entries.items() if other != key}, name)


def _is_same(entry: Entry, old: Entry, field: str) -> bool:
    """Whether a stored entry has the same mistake. A status belongs to the chapter it is from."""
    fields = ("status", "last_seen") if field == "status" else (field,)
    return all(getattr(entry, name) == getattr(old, name) for name in fields)


def _rename(memory: WorldState, chapters: list[Chapter], entry: Entry, name: str) -> None:
    """Put a new name into everything the app has noted. The chapters themselves stay as they are."""
    put = renaming(entry, name, list(memory.characters.values()))
    for noted, fields in (
        (memory.characters.values(), ("description", "status")),
        (memory.locations.values(), ("description",)),
        (chapters, ("summary", "scene_prompt", "image_prompt")),
    ):
        for item in noted:
            for field in fields:
                if text := getattr(item, field):
                    setattr(item, field, put(text))
    entry.name = name


def _join(kept: Entry, entry: Entry, changed: dict[str, Optional[str]]) -> None:
    kept.description = changed.get("description") or kept.description or entry.description
    if not isinstance(kept, Character) or not isinstance(entry, Character):
        return
    if entry.portrait and not kept.portrait:
        kept.portrait, kept.previous_portrait = entry.portrait, entry.previous_portrait
        kept.looks, kept.previous_looks = entry.looks or kept.looks, entry.previous_looks
    kept.looks = changed.get("looks") or kept.looks or entry.looks
    if "status" in changed or (entry.last_seen or 0) > (kept.last_seen or 0):
        kept.status = entry.status or kept.status
    kept.last_seen = max(kept.last_seen or 0, entry.last_seen or 0) or None


def _everywhere(
    state: WorldState, kind: Kind, entry_id: str, edit: Callable[[WorldState, list[Chapter], str], Optional[Entry]]
) -> None:
    """Edit an entry now and wherever it is stored. edit returns the one that is there afterwards, if any."""
    name = getattr(state, kind)[entry_id].name
    for memory, chapters in _memories(state):
        key = _key(getattr(memory, kind), entry_id, name)
        if key is None:
            continue
        entry = getattr(memory, kind)[key]
        casts = [
            [find_entry(memory.characters, mention, partial=True) or mention for mention in chapter.characters_in_scene]
            for chapter in chapters
        ]
        now = edit(memory, chapters, key)
        for chapter, cast in zip(chapters, casts):
            people = [now if person is entry else person for person in cast]
            names = [person if isinstance(person, str) else person.name for person in people if person]
            chapter.characters_in_scene = list(dict.fromkeys(names))


def _key(entries: Entries, entry_id: str, name: str) -> Optional[str]:
    """Where an entry is in a stored copy. In another version of a chapter its id can be someone else's."""
    if entry_id in entries and entries[entry_id].name == name:
        return entry_id
    entry = find_entry(entries, name)
    return next((key for key, value in entries.items() if value is entry), None)


def _memories(state: WorldState) -> Iterator[tuple[WorldState, list[Chapter]]]:
    """The people and places now, then each stored copy, with the chapters whose notes go with it.

    Changes to a copy are stored when the loop goes on.
    """
    yield state, state.chapters
    for chapter in state.chapters:
        if chapter.entity_context is not None:
            before = WorldState.from_dict(chapter.entity_context)
            yield before, []
            chapter.entity_context = before.entities()
        for version in chapter.other_versions:
            after = WorldState.from_dict(version.after)
            yield after, [version.chapter]
            version.after = after.entities()
