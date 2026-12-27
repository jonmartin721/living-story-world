"""Corrections by the reader to what the story remembers.

Rewriting or deleting a chapter, or going back to one of its versions, brings back the people and
places as they were stored at the time. keep_corrections puts the corrections since then into those.
"""

from __future__ import annotations

from typing import Iterable, Iterator, Literal, Optional, Union

from .memory import find_entry, same_name
from .models import Chapter, Character, Location, WorldState

Kind = Literal["characters", "locations"]
Entry = Union[Character, Location]
Entries = dict[str, Entry]


class NameTakenError(ValueError):
    def __init__(self, name: str) -> None:
        super().__init__(f"{name} already exists. Choose another name, or join the two.")


def correct(state: WorldState, kind: Kind, key: str, changes: dict[str, Optional[str]]) -> None:
    """Change a person or place. What is written so far has their old name, so that is remembered too."""
    entries: Entries = getattr(state, kind)
    entry = entries[key]
    changes = {field: value for field, value in changes.items() if value != getattr(entry, field)}
    if name := changes.get("name"):
        for other in entries.values():
            if other is not entry and same_name(other.name, name):
                raise NameTakenError(other.name)
        _spell_out_casts(state)
        entry.other_names = [other for other in _used_names(state, kind, entry) if not same_name(other, name)]
    for field, value in changes.items():
        setattr(entry, field, value)
    entry.corrected = _unique([*entry.corrected, *changes])


def join(state: WorldState, kind: Kind, key: str, into: str) -> None:
    """Make two entries for the same person or place one. The second keeps its details."""
    entries: Entries = getattr(state, kind)
    kept, other = entries[into], entries[key]
    kept.other_names = _unique([*kept.other_names, *_used_names(state, kind, other)])
    _merge(kept, other)
    del entries[key]
    kept.joined = True
    details = [field for field in ("name", "description", "looks") if getattr(kept, field, None)]
    kept.corrected = _unique([*kept.corrected, *details])


def forget(state: WorldState, kind: Kind, key: str) -> None:
    """Remove a person or place, also from what is stored, or they would be back with an older version."""
    entries: Entries = getattr(state, kind)
    entry = entries[key]
    for copy in _copies(state):
        stored = copy.get(kind, {})
        for stored_key in [k for k, item in stored.items() if _now(k, item["name"], entries) is entry]:
            del stored[stored_key]
    if kind == "characters":
        _spell_out_casts(state)
        names = [entry.name, *entry.other_names]
        for chapter, _ in _casts(state):
            chapter.characters_in_scene = [
                mention for mention in chapter.characters_in_scene if not any(same_name(mention, name) for name in names)
            ]
    del entries[key]


def keep_corrections(earlier: WorldState, now: WorldState, chapter: int) -> None:
    """Give the people and places of an earlier or rewritten state what has been corrected since.

    People also get the looks and portraits they have now. chapter is the number of the one that
    is not the same in both, so a status from it is left alone.
    """
    for kind in ("characters", "locations"):
        _keep(getattr(earlier, kind), getattr(now, kind), chapter, partial=kind == "characters")


def _keep(entries: Entries, latest: Entries, chapter: int, partial: bool) -> None:
    now = {key: _now(key, entry.name, latest) for key, entry in entries.items()}
    if partial:
        found = [id(entry) for entry in now.values()]
        for key, entry in entries.items():
            similar = now[key] or _now(key, entry.name, latest, partial=True)
            if similar and id(similar) not in found:
                now[key] = similar
    corrected: dict[str, Entry] = {}
    for key in sorted(now, key=lambda key: latest.get(key) is not now[key]):
        entry = now[key]
        if entry is None:
            continue
        first = next((other for other, taken in corrected.items() if taken is entry), None)
        if first is None:
            corrected[key] = entry
        elif entry.joined:
            _merge(entries[first], entries.pop(key))
    others = [entry.name for key, entry in entries.items() if key not in corrected]
    for key, entry in corrected.items():
        name_is_free = not any(same_name(entry.name, name) for name in others)
        _apply(entries[key], entry, chapter, name_is_free)


def _apply(entry: Entry, now: Entry, chapter: int, name_is_free: bool) -> None:
    fields = [field for field in now.corrected if field != "name" or name_is_free]
    if isinstance(entry, Character) and isinstance(now, Character):
        entry.looks = now.looks or entry.looks
        if now.portrait or now.joined:
            entry.portrait, entry.previous_portrait = now.portrait, now.previous_portrait
            entry.previous_looks = now.previous_looks
        if entry.last_seen != now.last_seen or (now.last_seen or 0) >= chapter:
            fields = [field for field in fields if field != "status"]
    if "name" in fields:
        entry.other_names = _unique([*entry.other_names, *now.other_names])
    for field in fields:
        setattr(entry, field, getattr(now, field))
    entry.corrected = _unique([*entry.corrected, *fields])
    entry.joined = entry.joined or now.joined


def _merge(kept: Entry, other: Entry) -> None:
    kept.description = kept.description or other.description
    if not isinstance(kept, Character) or not isinstance(other, Character):
        return
    if not kept.looks and not kept.portrait:
        kept.looks, kept.portrait = other.looks, other.portrait
        kept.previous_looks, kept.previous_portrait = other.previous_looks, other.previous_portrait
    if other.status and ((other.last_seen or 0) > (kept.last_seen or 0) or not kept.status):
        kept.status = other.status
        kept.corrected = [field for field in kept.corrected if field != "status"]
        kept.corrected += [field for field in other.corrected if field == "status"]
    kept.last_seen = max(kept.last_seen or 0, other.last_seen or 0) or None


def _now(key: str, name: str, latest: Entries, *, partial: bool = False) -> Optional[Entry]:
    """Who or what a stored entry is now. In another version of a chapter its id can be someone else's."""
    same = latest.get(key)
    if same and (same.name == name or find_entry({key: same}, name, partial=partial)):
        return same
    return find_entry(latest, name, partial=partial)


def _spell_out_casts(state: WorldState) -> None:
    """Replace short names in the casts of chapters, before somebody else's new name makes them unclear."""
    for chapter, people in _casts(state):
        cast = []
        for mention in chapter.characters_in_scene:
            person = None if find_entry(people, mention) else find_entry(people, mention, partial=True)
            cast.append(person.name if person else mention)
        chapter.characters_in_scene = _unique(cast)


def _used_names(state: WorldState, kind: Kind, entry: Entry) -> list[str]:
    """What someone is called in what is written. A name the reader has given them since then isn't there."""
    written = [mention for chapter, _ in _casts(state) for mention in chapter.characters_in_scene]
    written += [item["name"] for copy in _copies(state) for item in copy.get(kind, {}).values()]
    given = "name" in entry.corrected and not any(same_name(entry.name, name) for name in written)
    return _unique([*entry.other_names, *([] if given else [entry.name])])


def _casts(state: WorldState) -> Iterator[tuple[Chapter, dict[str, Character]]]:
    """Every chapter and other version, with the people its cast is about."""
    for chapter in state.chapters:
        yield chapter, state.characters
        for version in chapter.other_versions:
            yield version.chapter, WorldState.from_dict(version.after).characters


def _copies(state: WorldState) -> Iterator[dict]:
    """The people and places as they were before each chapter and after its other versions."""
    for chapter in state.chapters:
        if chapter.entity_context is not None:
            yield chapter.entity_context
        for version in chapter.other_versions:
            yield version.after


def _unique(values: Iterable[str]) -> list[str]:
    return [value for value in dict.fromkeys(values) if value.strip()]
