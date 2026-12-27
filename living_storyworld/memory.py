"""What the story remembers between chapters, and how much of it the next one is told."""

from __future__ import annotations

import math
import re
import unicodedata
from pathlib import Path
from typing import Callable, Sequence, Union

from .chapter_text import without_comments
from .models import Chapter, ChapterNotes, Character, Location, WorldState
from .prompts import section
from .storage import slugify

FULL_CHAPTERS = 3
RECENT_SUMMARIES = 3
MAX_PASSAGES = 5
TITLES = set(
    "the a an mr mrs ms miss dr sir lady lord dame old young little big king queen prince princess captain "
    "professor father mother brother sister uncle aunt master madam saint".split()
)


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text).casefold()
    return [word for word in re.findall(r"\w+", text) if word not in {"a", "an", "the"}]


def _is_part_of(short: str, full: str) -> bool:
    """Whether short is the same person as full, without a surname or title.

    "Bryn" is part of "Captain Bryn" and "Bryn of the Pier", but "Bryn's mother" and "the mother
    of Bryn" are somebody else.
    """
    own = re.split(r"\sof\s", re.sub(r".*(?:['\u2019]s|s['\u2019])\s", "", full))[0]
    return set(_words(short)) < set(_words(full)) and set(_words(short)) <= set(_words(own))


def find_entry(entries: dict, name: str, *, partial: bool = False):
    """The entry already kept under a name. partial also accepts a missing surname or title."""
    words = set(_words(name))
    exact = [entry for entry in entries.values() if set(_words(entry.name)) == words]
    if exact or not partial:
        return exact[0] if exact else None
    similar = [entry for entry in entries.values() if _is_part_of(name, entry.name) or _is_part_of(entry.name, name)]
    return similar[0] if len(similar) == 1 else None


def _new_id(entries: dict, name: str) -> str:
    base = slugify(name[:80])
    number, entry_id = 2, base
    while entry_id in entries:
        entry_id, number = f"{base}-{number}", number + 1
    return entry_id


def people_of(chapter: Chapter, state: WorldState) -> list[Character]:
    """Who is in a chapter. Its notes may leave out a title or a surname."""
    people = (find_entry(state.characters, name, partial=True) for name in chapter.characters_in_scene)
    return [person for person in people if person]


def remember(state: WorldState, notes: ChapterNotes, chapter_number: int) -> None:
    """Add a chapter's people and places. Descriptions stay fixed and a person's status moves on."""
    for entry in notes.characters:
        person = find_entry(state.characters, entry["name"], partial=True)
        if person is None:
            person = Character(id=_new_id(state.characters, entry["name"]), name=entry["name"])
            state.characters[person.id] = person
        person.description = person.description or entry.get("description") or None
        person.looks = person.looks or entry.get("looks") or None
        person.status = entry.get("status") or person.status
        person.last_seen = chapter_number
    for entry in notes.locations:
        place = find_entry(state.locations, entry["name"])
        if place is None:
            place = Location(id=_new_id(state.locations, entry["name"]), name=entry["name"])
            state.locations[place.id] = place
        place.description = place.description or entry.get("description") or None


def story_so_far(state: WorldState, chapters_dir: Path, wanted: str, budget: int) -> str:
    """The part of the story the next chapter needs most, in at most budget characters.

    That is the latest chapters word for word, the summaries of the chapters before them and,
    with room to spare, passages from those. wanted is text about what comes next: when not
    everything fits, the chapters that share its rarer words come first.
    """
    if not state.chapters:
        return ""
    wanted = f"{wanted}\n{_recap(state.chapters[-1])}"

    people = _within(_people(state), budget // 5)
    places = _within(_places(state), budget // 10)
    latest = _latest_in_full(state.chapters, chapters_dir, budget // 2)
    earlier = state.chapters[: -len(latest)]
    budget -= sum(len(part) for part in (*people, *places, *latest))

    recaps = _choose_recaps(earlier, wanted, budget)
    budget -= sum(len(recap) for recap in recaps)
    passages = _choose_passages(earlier, chapters_dir, wanted, budget)
    return "".join(
        [
            section("People", "\n".join(people)),
            section("Places", "\n".join(places)),
            section("Earlier chapters", "\n\n".join(recaps)),
            section("Passages from earlier chapters", "\n\n".join(passages)),
            section("Latest chapters in full" if len(latest) > 1 else "Previous chapter in full", "\n\n".join(latest)),
        ]
    )


def _short_names(person: Character, everyone: list[Character]) -> list[str]:
    """The first and last word of a name, unless someone else shares it or it is only a title."""
    words = person.name.split()
    taken = {word.lower() for other in everyone if other is not person for word in other.name.split()}
    return [word for word in {words[0], words[-1]} if not _is_title(word) and word.lower() not in taken]


def _is_title(word: str) -> bool:
    return word.lower().rstrip(".") in TITLES


def renaming(entry: Union[Character, Location], name: str, everyone: list[Character]) -> Callable[[str], str]:
    """A function that puts a new name for a person or place into a text.

    When Bryn Vale becomes Mara Vale, "Bryn" becomes "Mara". When the Keeper does, "the Keeper"
    becomes "Mara Vale".
    """
    old, new = entry.name.split(), name.split()
    old_words, new_words = entry.name.removeprefix("The "), name.removeprefix("The ")
    in_sentence = f"the {new_words}" if name.startswith("The ") else name
    names = {
        # A text can have the new name already, as when Bryn becomes Bryn Vale.
        **{known: known for known in (name, in_sentence, new_words)},
        f"The {old_words}": name,
        f"the {old_words}": in_sentence,
        entry.name: name,
    }
    if isinstance(entry, Character) and old:
        for word in _short_names(entry, everyone):
            part = word if word in new else new[0] if word == old[0] else new[-1]
            names.setdefault(word, part if _is_title(old[0]) == _is_title(new[0]) else name)
    longest_first = sorted(filter(None, names), key=len, reverse=True)
    pattern = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, longest_first))})(?!\w)")
    return lambda text: pattern.sub(lambda match: names[match.group()], text)


def _mentions(scene: str, state: WorldState) -> list[tuple[int, Character]]:
    """Everyone with known looks who is in the scene, with the position after their name.

    Someone's belongings do not count, since "Thorne's letter" does not put Thorne in the picture.
    """
    everyone = [person for person in state.characters.values() if person.name.strip()]
    found = []
    for person in everyone:
        names = "|".join(re.escape(name) for name in [person.name, *_short_names(person, everyone)])
        mention = re.search(rf"(?<!\w)(?:{names})(?!\w|['\u2019]s\b)", scene)
        if person.looks and mention:
            found.append((mention.end(), person))
    return sorted(found, key=lambda entry: entry[0])


def people_in(scene: str, state: WorldState) -> list[Character]:
    return [person for _, person in _mentions(scene, state)]


def with_looks(scene: str, state: WorldState, pictured: Sequence[Character] = ()) -> str:
    """A picture's description with everyone's looks after the first mention of their name.

    Looks in a sentence of their own get a person drawn twice. pictured are the people whose
    portraits go along as image 1, image 2 and so on.
    """
    numbers = {person.id: number for number, person in enumerate(pictured, 1)}
    for end, person in reversed(_mentions(scene, state)):
        looks = (person.looks or "").strip().rstrip(".")
        if person.id in numbers:
            looks = f"the person in image {numbers[person.id]}, {looks}"
        scene = f"{scene[:end]} ({looks}){scene[end:]}"
    return scene


def keep_appearances(earlier: WorldState, now: WorldState) -> None:
    """Give the people of an earlier or rewritten state the looks and portraits they have now.

    In another version of a chapter their id can be someone else's, so the name has to match.
    """
    for person_id, person in earlier.characters.items():
        same = {person_id: now.characters[person_id]} if person_id in now.characters else {}
        latest = find_entry(same, person.name, partial=True) or find_entry(now.characters, person.name, partial=True)
        if latest:
            person.looks = latest.looks or person.looks
            if latest.portrait:
                person.portrait, person.previous_portrait = latest.portrait, latest.previous_portrait
                person.previous_looks = latest.previous_looks


def cuts_previous_chapter(state: WorldState, chapters_dir: Path, story: str) -> bool:
    """Whether story, made by story_so_far, leaves out some or all of the previous chapter."""
    return bool(state.chapters) and _prose(chapters_dir, state.chapters[-1]) not in story


def _latest_in_full(chapters: list[Chapter], chapters_dir: Path, budget: int) -> list[str]:
    """The previous chapter, cut to its ending if it is long, and those before it that fit whole."""
    *before, previous = chapters[-FULL_CHAPTERS:]
    text = _ending(_prose(chapters_dir, previous), budget)
    latest = [f"Chapter {previous.number}: {previous.title}\n\n{text}" if text else _recap(previous)]
    for chapter in reversed(before):
        budget -= len(latest[0])
        text = _prose(chapters_dir, chapter)
        if not text or len(text) > budget:
            break
        latest.insert(0, f"Chapter {chapter.number}: {chapter.title}\n\n{text}")
    return latest


def _people(state: WorldState) -> list[str]:
    """One line per person, the most recently seen first."""
    lines = []
    for person in sorted(state.characters.values(), key=lambda person: person.last_seen or 0, reverse=True):
        line = f"- {person.name}: {person.description or 'no description'}"
        if person.looks:
            line += f" Looks: {person.looks}"
        if person.status:
            line += f" After chapter {person.last_seen}: {person.status}"
        lines.append(line)
    return lines


def _places(state: WorldState) -> list[str]:
    return [f"- {place.name}: {place.description or 'no description'}" for place in reversed(state.locations.values())]


def _recap(chapter: Chapter) -> str:
    lines = [f"Chapter {chapter.number}: {chapter.title}", chapter.summary or ""]
    if chapter.chosen:
        lines.append(f"The reader then chose: {chapter.chosen.text}")
    return "\n".join(line for line in lines if line)


def _choose_recaps(chapters: list[Chapter], wanted: str, budget: int) -> list[str]:
    """Every chapter in order: summaries for the recent and relevant ones, titles where those do not fit."""
    recaps = [_recap(chapter) for chapter in chapters]
    chosen = [f"Chapter {chapter.number}: {chapter.title}" for chapter in chapters]
    budget -= sum(len(title) for title in chosen)
    recent = list(range(len(chapters)))[: -RECENT_SUMMARIES - 1 : -1]
    ranked = _rank(recaps, wanted)
    rest = [index for index in reversed(range(len(chapters))) if index not in ranked]
    for index in dict.fromkeys(recent + ranked + rest):
        extra = len(recaps[index]) - len(chosen[index])
        if extra <= budget:
            chosen[index] = recaps[index]
            budget -= extra
    # A very long story runs out of room even for titles. The oldest go first.
    while budget < 0 and chosen:
        budget += len(chosen.pop(0))
    return chosen


def _choose_passages(chapters: list[Chapter], chapters_dir: Path, wanted: str, budget: int) -> list[str]:
    """Paragraphs of earlier chapters that share the rarest words with what comes next, in story order."""
    paragraphs = [
        f"Chapter {chapter.number}: {paragraph}"
        for chapter in chapters
        for paragraph in _prose(chapters_dir, chapter).split("\n\n")
        if len(paragraph) > 80
    ]
    chosen = []
    for index in _rank(paragraphs, wanted)[:MAX_PASSAGES]:
        if len(paragraphs[index]) <= budget:
            chosen.append(index)
            budget -= len(paragraphs[index])
    return [paragraphs[index] for index in sorted(chosen)]


def _rank(texts: list[str], wanted: str) -> list[int]:
    """Indexes of the texts that share words with wanted, best first. Words found in few texts count more."""
    documents = [set(_words(text)) for text in texts]
    scores = [0.0] * len(texts)
    for word in set(_words(wanted)):
        holders = [index for index, document in enumerate(documents) if word in document]
        for index in holders:
            scores[index] += math.log(len(texts) / len(holders)) / math.sqrt(len(documents[index]))
    return sorted((index for index, score in enumerate(scores) if score), key=lambda index: -scores[index])


def _prose(chapters_dir: Path, chapter: Chapter) -> str:
    """A saved chapter without its heading."""
    try:
        return without_title((chapters_dir / chapter.filename).read_text(encoding="utf-8"), chapter.title)
    except OSError:
        return ""


def without_title(markdown: str, title: str) -> str:
    """The text of a chapter as the reader shows it. A first heading that isn't its title stays."""
    text = without_comments(markdown).strip()
    heading = re.match(r"#{1,3} ([^\n]+)\n*", text)
    if heading and without_number(heading.group(1)).lower() == title.strip().lower():
        text = text[heading.end() :]
    return text.strip()


def without_number(heading: str) -> str:
    """The title in a heading such as "Chapter 3: The Fog"."""
    return re.sub(r"^chapter\s+\w+\s*[:.—–-]\s*", "", heading, flags=re.IGNORECASE).strip()


def _ending(text: str, limit: int) -> str:
    """The text, or as many of its last paragraphs as fit."""
    if len(text) <= limit:
        return text
    kept = _within(reversed(re.split(r"\n+", text)), limit)
    return "\n\n".join(["[...]", *reversed(kept)]) if kept else ""


def _within(texts, limit: int) -> list[str]:
    """The first texts that fit in limit characters together."""
    kept = []
    for text in texts:
        limit -= len(text)
        if limit < 0:
            break
        kept.append(text)
    return kept
