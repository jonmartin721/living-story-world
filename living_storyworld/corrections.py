"""Corrections by the reader to what the story remembers.

Rewriting or deleting a chapter, or going back to one of its versions, brings back the people and
places as they were stored at the time. keep_corrections puts the corrections since then into those.

Whoever has the same name in the notes of two versions is the same person. That doesn't change when
the reader gives them another name, so noted_as has the one from the notes. Similar names don't count:
a correction that has to be made again is better than one that changes or deletes somebody else.
"""

from __future__ import annotations

from typing import Iterable, Iterator, Literal, Mapping, Optional, Union

from .memory import find_entry, new_id, same_name
from .models import Chapter, ChapterNotes, Character, Location, WorldState

Kind = Literal["characters", "locations"]
Entry = Union[Character, Location]
Entries = dict[str, Entry]
People = dict[str, Character]
Stored = Mapping[str, Union[Entry, dict]]
KINDS: tuple[Kind, ...] = ("characters", "locations")


class NameTakenError(ValueError):
    """Somebody else has the name, here or in another version of a chapter."""


def correct(state: WorldState, kind: Kind, key: str, changes: dict[str, Optional[str]]) -> None:
    """Change a person or place. What is written so far has their old name, so that is remembered too."""
    entries: Entries = getattr(state, kind)
    entry = entries[key]
    changes = {field: value for field, value in changes.items() if value != getattr(entry, field)}
    if name := changes.get("name"):
        hidden = (other for other in getattr(state, f"absent_{kind}").values() if not same_name(other.name, name))
        for other in (*entries.values(), *hidden):
            if other is entry or not find_entry({"": other}, name):
                continue
            if same_name(other.name, name):
                raise NameTakenError(f"{other.name} already exists. Choose another name, or join the two.")
            # The old chapters would be about both.
            raise NameTakenError(f"Earlier chapters call {other.name} {name}. Choose another name.")
        _refuse_name_of_another(state, kind, name, entry)
        if kind == "characters":
            _spell_out_casts(state)
        entry.other_names = [other for other in _used_names(state, kind, entry) if other != name]
        entry.noted_as = _noted_as(entry)
    if isinstance(entry, Character) and entry.portrait and "looks" in changes:
        # Portraits from before 3.2 don't say.
        entry.drawn_from = entry.drawn_from or entry.looks
    for field, value in changes.items():
        setattr(entry, field, value)
    entry.corrected = _unique([*entry.corrected, *changes])


def join(state: WorldState, kind: Kind, key: str, into: str) -> None:
    """Make two entries for the same person or place one. The second keeps its details."""
    entries: Entries = getattr(state, kind)
    kept, other = entries[into], entries[key]
    _refuse_name_of_another(state, kind, kept.name, kept, other)
    if kind == "characters":
        _spell_out_casts(state)
    kept.other_names = _unique([*kept.other_names, *_used_names(state, kind, other)])
    kept.noted_as = list(dict.fromkeys([*_noted_as(kept), *_noted_as(other)]))
    _merge(kept, other)
    del entries[key]
    kept.joined = True
    # What the reader has emptied stays empty too.
    details = [
        field for field in ("name", "description", "looks") if getattr(kept, field, None) or field in other.corrected
    ]
    kept.corrected = _unique([*kept.corrected, *details])


def forget(state: WorldState, kind: Kind, key: str) -> None:
    """Remove a person or place, also from what is stored, or they would be back with an older version."""
    entries: Entries = getattr(state, kind)
    absent: Entries = getattr(state, f"absent_{kind}")
    entry = entries[key]
    if kind == "characters":
        for chapter, *people in _casts(state):
            others = [_without(entry, them, state) for them in people]
            chapter.characters_in_scene = [
                mention for mention in chapter.characters_in_scene if _is_about_others(mention, people, others)
            ]
    for stored in _copies(state.chapters, kind):
        for stored_key in _keys_of(entry, stored, entries, absent):
            del stored[stored_key]
    del entries[key]


def keep_corrections(earlier: WorldState, now: WorldState, chapter: int) -> None:
    """Give the people and places of an earlier or rewritten state what has been corrected since.

    People also get the looks and portraits they have now. chapter is the number of the one that
    is not the same in both, so a status from it is left alone. Who and what isn't in the earlier
    state is set aside there, because another version may have them.
    """
    for kind in KINDS:
        latest, aside = getattr(now, kind), getattr(now, f"absent_{kind}")
        found = _keep(getattr(earlier, kind), latest, aside, chapter)
        absent: Entries = {}
        for key, entry in (*latest.items(), *aside.items()):
            if id(entry) not in found and (entry.corrected or entry.joined):
                absent[new_id(absent, entry.name) if key in absent else key] = entry
        setattr(earlier, f"absent_{kind}", absent)


def bring_back(state: WorldState, notes: ChapterNotes, chapter: int) -> None:
    """Add who and what was set aside again, with their corrections, if a new chapter has them by name."""
    for kind in KINDS:
        entries, absent = getattr(state, kind), getattr(state, f"absent_{kind}")
        for name in [noted["name"] for noted in getattr(notes, kind)]:
            aside = find_entry(absent, name)
            if aside is None or find_entry(entries, name):
                continue
            del absent[next(key for key, entry in absent.items() if entry is aside)]
            back = type(aside)(id=new_id(entries, name), name=name)
            _apply(back, aside, chapter, [other for entry in entries.values() for other in _names(entry)])
            entries[back.id] = back


def drop_unused(state: WorldState) -> None:
    """Drop the corrections of whoever and whatever is in no version of a chapter anymore."""
    for kind in KINDS:
        absent = getattr(state, f"absent_{kind}")
        used = {id(entry) for stored in _copies(state.chapters, kind) for entry in _match(stored, absent).values()}
        setattr(state, f"absent_{kind}", {key: entry for key, entry in absent.items() if id(entry) in used})


def corrected_since(earlier: WorldState, now: WorldState) -> list[Entry]:
    """The people and places with corrections that the earlier state doesn't have yet."""
    return [
        entry
        for kind in KINDS
        for key, entry in getattr(now, kind).items()
        if entry.corrected and not _now(key, entry, getattr(earlier, kind))
    ]


def _keep(entries: Entries, latest: Entries, aside: Entries, chapter: int) -> set[int]:
    """Correct the entries, and return the ids of the objects they are now."""
    corrected: Entries = {}
    for key, entry in _match(entries, latest, aside).items():
        first = next((other for other, taken in corrected.items() if taken is entry), None)
        if first is None:
            corrected[key] = entry
        else:
            _merge(entries[first], entries.pop(key))
    renamed = [key for key, now in corrected.items() if "name" in now.corrected and now.name != entries[key].name]
    names = {key: _names(entry) for key, entry in entries.items() if key not in renamed}
    for key, entry in corrected.items():
        _apply(entries[key], entry, chapter, [name for other in names if other != key for name in names[other]])
        names[key] = _names(entries[key])
    return {id(entry) for entry in corrected.values()}


def _apply(entry: Entry, now: Entry, chapter: int, taken: list[str]) -> None:
    """Give an entry the corrections there are now, but none of the names that others have there."""
    fields = [field for field in now.corrected if field != "name" or not _is_in(now.name, taken)]
    if isinstance(entry, Character) and isinstance(now, Character):
        entry.looks = now.looks or entry.looks
        if now.portrait or now.joined:
            entry.portrait, entry.drawn_from = now.portrait, now.drawn_from
            entry.previous_portrait, entry.previous_looks = now.previous_portrait, now.previous_looks
        if entry.last_seen != now.last_seen or (now.last_seen or 0) >= chapter:
            fields = [field for field in fields if field != "status"]
    for field in fields:
        setattr(entry, field, getattr(now, field))
    earlier = [name for name in (*entry.other_names, *now.other_names) if name != entry.name and not _is_in(name, taken)]
    entry.other_names = _unique(earlier)
    entry.corrected = _unique([*entry.corrected, *fields])
    entry.noted_as = now.noted_as or entry.noted_as
    entry.joined = entry.joined or now.joined


def _merge(kept: Entry, other: Entry) -> None:
    kept.description = kept.description or other.description
    if not isinstance(kept, Character) or not isinstance(other, Character):
        return
    if not kept.looks and not kept.portrait:
        kept.looks, kept.portrait, kept.drawn_from = other.looks, other.portrait, other.drawn_from
        kept.previous_looks, kept.previous_portrait = other.previous_looks, other.previous_portrait
    if other.status and ((other.last_seen or 0) > (kept.last_seen or 0) or not kept.status):
        kept.status = other.status
        kept.corrected = [field for field in kept.corrected if field != "status"]
        kept.corrected += [field for field in other.corrected if field == "status"]
    kept.last_seen = max(kept.last_seen or 0, other.last_seen or 0) or None


def _refuse_name_of_another(state: WorldState, kind: Kind, name: str, *owners: Entry) -> None:
    """Refuse a name that would be for two people or places in a version of a chapter that has them both."""
    entries, absent = getattr(state, kind), getattr(state, f"absent_{kind}")
    for chapter in state.chapters:
        for stored in _copies([chapter], kind):
            now = _match(stored, entries, absent)
            theirs = [key for key, entry in now.items() if any(entry is owner for owner in owners)]
            others = [other for key, item in stored.items() if key not in theirs for other in _names(item)]
            others += [other for key, entry in now.items() if key not in theirs for other in _names(entry)]
            if theirs and _is_in(name, others):
                both = f"{stored[theirs[0]]['name']} and {name}"
                raise NameTakenError(
                    f"Another version of chapter {chapter.number} has both {both}. Choose another name."
                )


def _names(entry: Union[Entry, dict]) -> list[str]:
    if isinstance(entry, dict):
        return [entry["name"], *entry.get("other_names", ())]
    return [entry.name, *entry.other_names]


def _is_in(name: str, names: Iterable[str]) -> bool:
    return any(same_name(name, other) for other in names)


def _noted_as(entry: Union[Entry, dict]) -> list[str]:
    """The names in the notes an entry is from. There are more once the reader has joined it with another."""
    if isinstance(entry, dict):
        return entry.get("noted_as") or [entry["name"]]
    return [*entry.noted_as] or [entry.name]


def _match(stored: Stored, latest: Mapping[str, Entry], aside: Optional[Mapping[str, Entry]] = None) -> Entries:
    """Who or what the stored entries are now, in latest or else among those who were set aside."""
    found = {key: _now(key, entry, latest) or _now(key, entry, aside or {}) for key, entry in stored.items()}
    now: Entries = {}
    # Of two who were joined, the one that keeps its details comes first.
    for key in sorted(found, key=lambda key: found[key] not in (latest.get(key), (aside or {}).get(key))):
        entry = found[key]
        # In an older world two entries can have the same name. They are two people until the reader joins them.
        if entry and (entry.joined or not any(entry is other for other in now.values())):
            now[key] = entry
    return now


def _now(key: str, stored: Union[Entry, dict], entries: Mapping[str, Entry]) -> Optional[Entry]:
    """What a stored entry is now. In another version of a chapter its id can be someone else's."""
    names, same = _noted_as(stored), entries.get(key)
    if same and _noted_as(same) == names:
        return same
    found = [entry for entry in entries.values() if any(_is_in(name, _noted_as(entry)) for name in names)]
    return same if any(entry is same for entry in found) else next(iter(found), None)


def _keys_of(entry: Entry, stored: Stored, latest: Mapping[str, Entry], aside: Mapping[str, Entry]) -> list[str]:
    return [key for key, now in _match(stored, latest, aside).items() if now is entry]


def _spell_out_casts(state: WorldState) -> None:
    """Replace short names in the casts of chapters, before a new name or a join makes them unclear."""
    for chapter, now, then in _casts(state):
        cast = []
        for mention in chapter.characters_in_scene:
            person = find_entry(then, mention, partial=True) or find_entry(now, mention, partial=True)
            cast.append(person.name if person and not find_entry(now, mention) else mention)
        chapter.characters_in_scene = _unique(cast)


def _used_names(state: WorldState, kind: Kind, entry: Entry) -> list[str]:
    """What someone is called in what is written. A name the reader has given them since then isn't there."""
    entries, absent = getattr(state, kind), getattr(state, f"absent_{kind}")
    written = _noted_as(entry)
    written += [stored[key]["name"] for stored in _copies(state.chapters, kind) for key in _keys_of(entry, stored, entries, absent)]
    if isinstance(entry, Character):
        for chapter, people, _ in _casts(state):
            others = _without(entry, people, state).values()
            found = {mention: find_entry(people, mention, partial=True) for mention in chapter.characters_in_scene}
            written += [mention for mention, person in found.items() if person and person not in others]
    given = "name" in entry.corrected and entry.name not in written
    return _unique([*entry.other_names, *([] if given else [entry.name])])


def _is_about_others(mention: str, people: list[People], others: list[People]) -> bool:
    """Whether a name in a cast is about somebody who is among the others, now or when the chapter was written."""
    found = [find_entry(them, mention, partial=True) for them in people]
    if any(found):
        return any(person in them.values() for person, them in zip(found, others))
    # With fewer people, an unclear name could suddenly be about somebody.
    return not any(find_entry(them, mention, partial=True) for them in others)


def _without(entry: Entry, people: People, state: WorldState) -> People:
    theirs = _keys_of(entry, people, state.characters, state.absent_characters)
    return {key: person for key, person in people.items() if key not in theirs}


def _casts(state: WorldState) -> Iterator[tuple[Chapter, People, People]]:
    """Every chapter and other version, with the people its cast is about and those there were after it.

    A short name that was clear then may be about somebody else now, or about nobody.
    """
    then = state.characters
    for chapter in reversed(state.chapters):
        yield chapter, state.characters, then
        for version in chapter.other_versions:
            people = WorldState.from_dict(version.after).characters
            yield version.chapter, people, people
        if chapter.entity_context is not None:
            then = WorldState.from_dict(chapter.entity_context).characters


def _copies(chapters: Iterable[Chapter], kind: Kind) -> Iterator[dict[str, dict]]:
    """The people or places as they were before each chapter and after its other versions."""
    for chapter in chapters:
        for copy in (chapter.entity_context, *(version.after for version in chapter.other_versions)):
            if copy and kind in copy:
                yield copy[kind]


def _unique(values: Iterable[str]) -> list[str]:
    return [value for value in dict.fromkeys(values) if value.strip()]
