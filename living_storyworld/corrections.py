"""Corrections by the reader to what the story remembers.

Rewriting or deleting a chapter, or going back to one of its versions, brings back the people and
places as they were stored at the time. keep_corrections puts the corrections since then into those.
"""

from __future__ import annotations

from typing import Collection, Iterable, Iterator, Literal, Optional, Union

from .memory import find_entry, is_one_person, may_be, new_id, same_name
from .models import Chapter, ChapterNotes, Character, Location, WorldState

Kind = Literal["characters", "locations"]
Entry = Union[Character, Location]
Entries = dict[str, Entry]


class NameTakenError(ValueError):
    def __init__(self, other: Entry, name: str) -> None:
        if same_name(other.name, name):
            reason = f"{other.name} already exists. Choose another name, or join the two."
        else:
            # The old chapters would be about both.
            reason = f"Earlier chapters call {other.name} {name}. Choose another name."
        super().__init__(reason)


def correct(state: WorldState, kind: Kind, key: str, changes: dict[str, Optional[str]]) -> None:
    """Change a person or place. What is written so far has their old name, so that is remembered too."""
    entries: Entries = getattr(state, kind)
    entry = entries[key]
    changes = {field: value for field, value in changes.items() if value != getattr(entry, field)}
    if name := changes.get("name"):
        # Whoever has the same name in another version counts as the same.
        hidden = (other for other in getattr(state, f"absent_{kind}").values() if not same_name(other.name, name))
        for other in (*entries.values(), *hidden):
            if other is not entry and find_entry({"": other}, name):
                raise NameTakenError(other, name)
        _spell_out_casts(state, [name])
        entry.other_names = [other for other in _used_names(state, kind, entry) if other != name]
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
    kept.other_names = _unique([*kept.other_names, *_used_names(state, kind, other)])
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
    entry = entries[key]
    names, everyone = {entry.name, *entry.other_names}, _everyone(kind, state)
    if kind == "characters":
        _spell_out_casts(state, names)
    absent: Entries = getattr(state, f"absent_{kind}")
    for copy in _copies(state):
        stored = copy.get(kind, {})
        now = _match({stored_key: item["name"] for stored_key, item in stored.items()}, entries, absent, everyone)
        for stored_key in [stored_key for stored_key, current in now.items() if current is entry]:
            names.add(stored.pop(stored_key)["name"])
    if kind == "characters":
        for chapter, _ in _casts(state):
            chapter.characters_in_scene = [
                mention for mention in chapter.characters_in_scene if not any(same_name(mention, name) for name in names)
            ]
    for absent_key in [absent_key for absent_key, other in absent.items() if any(find_entry({"": other}, name) for name in names)]:
        del absent[absent_key]
    del entries[key]


def keep_corrections(earlier: WorldState, now: WorldState, chapter: int) -> None:
    """Give the people and places of an earlier or rewritten state what has been corrected since.

    People also get the looks and portraits they have now. chapter is the number of the one that
    is not the same in both, so a status from it is left alone. Who and what isn't in the earlier
    state is set aside there, because another version may have them.
    """
    for kind in ("characters", "locations"):
        absent_kind = f"absent_{kind}"
        latest, aside = getattr(now, kind), getattr(now, absent_kind)
        matched = _keep(getattr(earlier, kind), latest, aside, chapter, _everyone(kind, now, earlier))
        seen: Entries = {}
        absent: Entries = {}
        for key, entry in (*latest.items(), *aside.items()):
            if find_entry(seen, entry.name):
                # Set aside before the reader corrected them once more
                continue
            key = new_id(seen, entry.name) if key in seen else key
            seen[key] = entry
            if id(entry) not in matched and (entry.corrected or entry.joined):
                absent[key] = entry
        setattr(earlier, absent_kind, absent)


def bring_back(state: WorldState, notes: ChapterNotes, chapter: int) -> None:
    """Add who and what was set aside again, with their corrections, if a new chapter has them by name."""
    for kind in ("characters", "locations"):
        entries, absent = getattr(state, kind), getattr(state, f"absent_{kind}")
        for name in [noted["name"] for noted in getattr(notes, kind)]:
            key = next((key for key, entry in absent.items() if find_entry({key: entry}, name)), None)
            if key is None or find_entry(entries, name):
                continue
            aside = absent.pop(key)
            back = type(aside)(id=new_id(entries, name), name=name)
            _apply(back, aside, chapter, name_is_free=not find_entry(entries, aside.name))
            entries[back.id] = back


def drop_unused(state: WorldState) -> None:
    """Drop the corrections of whoever and whatever is in no version of a chapter anymore."""
    for kind in ("characters", "locations"):
        absent, used = getattr(state, f"absent_{kind}"), set()
        for copy in _copies(state):
            stored = {key: item["name"] for key, item in copy.get(kind, {}).items()}
            used |= {id(entry) for entry in _match(stored, absent, {}).values()}
        setattr(state, f"absent_{kind}", {key: entry for key, entry in absent.items() if id(entry) in used})


def corrected_since(earlier: WorldState, now: WorldState) -> list[Entry]:
    """The people and places with corrections that the earlier state doesn't have yet."""
    return [
        entry
        for kind in ("characters", "locations")
        for entry in getattr(now, kind).values()
        if entry.corrected and not find_entry(getattr(earlier, kind), entry.name, partial=kind == "characters")
    ]


def _keep(entries: Entries, latest: Entries, aside: Entries, chapter: int, everyone: Collection[str]) -> set[int]:
    """Correct the entries, and return the ids of the objects they are now."""
    now = _match({key: entry.name for key, entry in entries.items()}, latest, aside, everyone)
    corrected: dict[str, Entry] = {}
    hidden = {id(entry) for entry in aside.values()}
    for key in sorted(now, key=lambda key: (id(now[key]) in hidden, latest.get(key) is not now[key])):
        entry = now[key]
        if entry is None:
            continue
        first = next((other for other, taken in corrected.items() if taken is entry), None)
        if first is None:
            corrected[key] = entry
        elif entry.joined:
            half = entries.pop(key)
            _merge(entries[first], half)
            spellings = [name for name in (half.name, *half.other_names) if not find_entry({"": entry}, name)]
            entries[first].other_names = _unique([*entries[first].other_names, *spellings])
    taken = [entry.name for key, entry in entries.items() if key not in corrected]
    for key, entry in corrected.items():
        name_is_free = not any(same_name(entry.name, name) for name in taken)
        _apply(entries[key], entry, chapter, name_is_free)
        taken.append(entries[key].name)
    return {id(entry) for entry in corrected.values()}


def _apply(entry: Entry, now: Entry, chapter: int, name_is_free: bool) -> None:
    fields = [field for field in now.corrected if field != "name" or name_is_free]
    if isinstance(entry, Character) and isinstance(now, Character):
        entry.looks = now.looks or entry.looks
        if now.portrait or now.joined:
            entry.portrait, entry.drawn_from = now.portrait, now.drawn_from
            entry.previous_portrait, entry.previous_looks = now.previous_portrait, now.previous_looks
        if entry.last_seen != now.last_seen or (now.last_seen or 0) >= chapter:
            fields = [field for field in fields if field != "status"]
    if "name" in fields:
        written = [entry.name] if not same_name(entry.name, now.name) else []
        entry.other_names = _unique([*entry.other_names, *now.other_names, *written])
    for field in fields:
        setattr(entry, field, getattr(now, field))
    entry.corrected = _unique([*entry.corrected, *fields])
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


def _match(
    stored: dict[str, str], latest: Entries, aside: Entries, everyone: Collection[str] = ()
) -> dict[str, Optional[Entry]]:
    """Who or what each of the stored names is now, in latest or else among those who were set aside.

    With everyone, the names in the whole story, a surname or title may be missing if that leaves no doubt.
    That doesn't go for who was set aside, because the reader can't see them.
    """
    now = {key: _now(key, name, latest) or _now(key, name, aside) for key, name in stored.items()}
    if everyone:
        likely = {key: entry or find_entry(latest, stored[key], partial=True) for key, entry in now.items()}
        for key, entry in likely.items():
            if now[key] or entry is None or not is_one_person(stored[key], everyone):
                continue
            # Someone who was joined from two people can be in a version as both of them.
            others = [stored[other] for other, same in likely.items() if same is entry and other != key]
            if len(others) <= entry.joined and not any(may_be(stored[key], other) for other in others):
                now[key] = entry
    return now


def _now(key: str, name: str, latest: Entries) -> Optional[Entry]:
    """Who or what a stored entry is now. In another version of a chapter its id can be someone else's."""
    same = latest.get(key)
    if same and (same.name == name or find_entry({key: same}, name)):
        return same
    return find_entry(latest, name)


def _spell_out_casts(state: WorldState, names: Collection[str]) -> None:
    """Replace whatever else someone is called in the casts of chapters, if one of the names would make that unclear."""
    for chapter, people in _casts(state):
        cast = []
        for mention in chapter.characters_in_scene:
            unclear = not find_entry(people, mention) and any(may_be(mention, name) for name in names)
            person = find_entry(people, mention, partial=True) if unclear else None
            cast.append(person.name if person else mention)
        chapter.characters_in_scene = _unique(cast)


def _used_names(state: WorldState, kind: Kind, entry: Entry) -> list[str]:
    """What someone is called in what is written. A name the reader has given them since then isn't there."""
    given = "name" in entry.corrected and not any(same_name(entry.name, name) for name in _written(state, kind))
    return _unique([*entry.other_names, *([] if given else [entry.name])])


def _casts(state: WorldState) -> Iterator[tuple[Chapter, dict[str, Character]]]:
    """Every chapter and other version, with the people its cast is about."""
    for chapter in state.chapters:
        yield chapter, state.characters
        for version in chapter.other_versions:
            yield version.chapter, WorldState.from_dict(version.after).characters


def _everyone(kind: Kind, *states: WorldState) -> set[str]:
    """Every name that people have, or nothing for places: The Old Mill is another one than The Mill."""
    if kind == "locations":
        return set()
    known = [person for state in states for person in (*state.characters.values(), *state.absent_characters.values())]
    names = {name for person in known for name in (person.name, *person.other_names)}
    return names.union(*(_written(state, kind) for state in states))


def _written(state: WorldState, kind: Kind) -> set[str]:
    """The names in the casts of all chapters and versions, and in what is stored with them."""
    names = {mention for chapter, _ in _casts(state) for mention in chapter.characters_in_scene}
    return names | {item["name"] for copy in _copies(state) for item in copy.get(kind, {}).values()}


def _copies(state: WorldState) -> Iterator[dict]:
    """The people and places as they were before each chapter and after its other versions."""
    for chapter in state.chapters:
        if chapter.entity_context is not None:
            yield chapter.entity_context
        for version in chapter.other_versions:
            yield version.after


def _unique(values: Iterable[str]) -> list[str]:
    return [value for value in dict.fromkeys(values) if value.strip()]
