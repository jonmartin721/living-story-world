"""What the story remembers between chapters, and how much of it the next one is told."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import replace
from pathlib import Path
from typing import Sequence

from .chapter_text import without_comments
from .models import Chapter, ChapterNotes, Character, Location, WorldState
from .prompts import section, with_other_names
from .storage import slugify

FULL_CHAPTERS = 3
RECENT_SUMMARIES = 3
MAX_PASSAGES = 5
# In characters, for the previous chapter
SHORTEST_RECAP = 400
# In characters. With less of a chapter to read, a model would make up its notes.
SHORTEST_PART = 200
# In characters. More without a space is a text in a language that has none.
LONGEST_WORD = 40
TITLES = set(
    "the a an mr mrs ms miss dr sir lady lord dame old young little big king queen prince princess captain "
    "professor father mother brother sister uncle aunt master madam saint".split()
)
ARTICLES = {"a", "an", "the"}


def _words(text: str) -> list[str]:
    words = _all_words(text)
    # An is a name too.
    return [word for word in words if word not in ARTICLES] or words


def _all_words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def _is_part_of(short: str, full: str) -> bool:
    """Whether short is the same person as full, without a surname or title.

    "Bryn" is part of "Captain Bryn" and "Bryn of the Pier", but "Bryn's mother" and "the mother
    of Bryn" are somebody else.
    """
    own = re.split(r"\sof\s", re.sub(r".*(?:['\u2019]s|s['\u2019])\s", "", full))[0]
    first, _, rest = own.partition(" ")
    # An Nguyen can be An, but an old woman can't.
    if first.casefold() in ARTICLES and rest[:1].islower():
        own = rest
    words = set(_words(short))
    return bool(words) and words != set(_words(full)) and words <= set(_all_words(own))


def _is_similar(entry: Character | Location, name: str) -> bool:
    """Whether a name only leaves out or adds a surname or title.

    Nothing can be added to an earlier name: Ada Stone, who was Stone before a correction, is not Ben Stone.
    """
    return _is_part_of(entry.name, name) or any(_is_part_of(name, known) for known in (entry.name, *entry.other_names))


def same_name(one: str, other: str) -> bool:
    """Whether two names are the same apart from capitals, articles and the order of the words."""
    words = set(_words(one)), set(_words(other))
    if any(words):
        return words[0] == words[1]
    return one.strip().casefold() == other.strip().casefold() != ""


def find_entry(entries: dict, name: str, *, partial: bool = False):
    """The entry already kept under a name, or else under an earlier one.

    partial also accepts a missing surname or title.
    """
    exact = (
        [entry for entry in entries.values() if same_name(entry.name, name)]
        or [entry for entry in entries.values() if any(same_name(other, name) for other in entry.other_names)]
        # A name from the notes isn't among the others while somebody else has it.
        or [entry for entry in entries.values() if any(same_name(noted, name) for noted in entry.noted_as)]
    )
    if exact or not partial:
        return exact[0] if exact else None
    similar = [entry for entry in entries.values() if _is_similar(entry, name)]
    return similar[0] if len(similar) == 1 else None


def new_id(entries: dict, name: str) -> str:
    base = slugify(name[:80])
    number, entry_id = 2, base
    while entry_id in entries:
        entry_id, number = f"{base}-{number}", number + 1
    return entry_id


def people_of(chapter: Chapter, state: WorldState) -> list[Character]:
    """Who is in a chapter. Its notes may leave out a title or a surname, or have two names for one person."""
    people = (find_entry(state.characters, name, partial=True) for name in chapter.characters_in_scene)
    return list({person.id: person for person in people if person}.values())


def remember(state: WorldState, notes: ChapterNotes, chapter_number: int) -> None:
    """Add a chapter's people and places. Descriptions stay fixed and a person's status moves on.

    What the reader has corrected stays, even if it is empty now.
    """
    renamed = [person for person in state.characters.values() if not person.joined and _is_noted_as_before(person, notes)]
    for entry in notes.characters:
        person = find_entry(state.characters, entry["name"], partial=True)
        if person in renamed and not find_entry({"": person}, entry["name"]) and _is_part_of(person.name, entry["name"]):
            # Dr Anne Stone, who the reader calls Anna, isn't Anna Reed as well.
            person = None
        if person is None:
            person = Character(id=new_id(state.characters, entry["name"]), name=entry["name"])
            state.characters[person.id] = person
        _fill(person, entry, "description", "looks")
        if entry.get("status"):
            person.status = entry["status"]
            person.corrected = [field for field in person.corrected if field != "status"]
        person.last_seen = chapter_number
    for entry in notes.locations:
        place = find_entry(state.locations, entry["name"])
        if place is None:
            place = Location(id=new_id(state.locations, entry["name"]), name=entry["name"])
            state.locations[place.id] = place
        _fill(place, entry, "description")


def _is_noted_as_before(person: Character, notes: ChapterNotes) -> bool:
    """Whether the notes have someone by a name they only had before a correction."""
    now = replace(person, other_names=[], noted_as=[])
    return any(
        find_entry({"": person}, entry["name"], partial=True) and not find_entry({"": now}, entry["name"], partial=True)
        for entry in notes.characters
    )


def _fill(known: Character | Location, noted: dict[str, str], *fields: str) -> None:
    for field in fields:
        if field not in known.corrected:
            setattr(known, field, getattr(known, field) or noted.get(field) or None)


def story_so_far(state: WorldState, chapters_dir: Path, wanted: str, budget: int) -> str:
    """The part of the story the next chapter needs most, in at most budget characters.

    That is the latest chapters word for word, the summaries of the chapters before them and,
    with room to spare, passages from those. wanted is text about what comes next: when not
    everything fits, the chapters that share its rarer words come first.
    """
    if not state.chapters:
        return ""
    wanted = f"{wanted}\n{_recap(state.chapters[-1])}"

    people = _people(state, budget // 5)
    places = _places(state, budget // 10)
    latest = _latest_in_full(state.chapters, chapters_dir, budget // 2)
    earlier = state.chapters[: -len(latest)]
    text = prose(chapters_dir, state.chapters[-1])
    if len(latest) > 1:
        heading = "Latest chapters in full"
    elif text and text in latest[0]:
        heading = "Previous chapter in full"
    else:
        heading = "How the previous chapter ended" if "[...]" in latest[0] else "Summary of the previous chapter"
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
            section(heading, "\n\n".join(latest)),
        ]
    )


# Scripts that are written without spaces between the words
UNSPACED = "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"


def _pattern(name: str) -> str:
    """Matches a name as a word of its own, but not in "Thorne's letter"."""
    exact = re.escape(name)
    # A single word in small letters is something else, such as "will" or "rose".
    written = f"(?i:{exact})" if len(name.split()) > 1 else f"(?:{exact}|{re.escape(name.upper())})"
    before = "" if re.match(f"[{UNSPACED}]", name) else r"(?<!\w)"
    after = "" if re.search(f"[{UNSPACED}]$", name) else r"(?!\w)"
    return f"{before}{written}{after}(?!['\u2019]s\\b)"


def _names_in_text(person: Character, everyone: list[Character]) -> set[str]:
    """What a text can call someone: their name, an earlier one, or the first or last word of those.

    A single word does not count if someone else shares it, or if it is only a title or whose
    relative they are, as in "Bryn's sister".
    """
    names = [name for name in (person.name, *person.other_names) if name.strip()]
    taken = {
        word.lower()
        for other in everyone
        if other is not person
        for name in (other.name, *other.other_names)
        for word in name.split()
    }
    ends = {word for name in names for word in (name.split()[0], name.split()[-1])}
    ends = {word for word in ends if not re.search(r"['\u2019]s?$", word)}
    return {*names, *(word for word in ends if not _is_title(word) and word.lower() not in taken)}


def _is_title(word: str) -> bool:
    return word.lower().rstrip(".") in TITLES


def _mentions(text: str, state: WorldState) -> list[tuple[int, Character]]:
    """Everyone who is in a text, with the position after their name."""
    everyone = [person for person in state.characters.values() if person.name.strip()]
    found = []
    for person in everyone:
        longest_first = sorted(_names_in_text(person, everyone), key=len, reverse=True)
        mention = re.search("|".join(map(_pattern, longest_first)), text)
        if mention:
            found.append((mention.end(), person))
    return sorted(found, key=lambda entry: entry[0])


def people_in(scene: str, state: WorldState) -> list[Character]:
    """Everyone in a scene whose looks are known."""
    return [person for _, person in _mentions(scene, state) if person.looks]


def with_looks(scene: str, state: WorldState, pictured: Sequence[Character] = ()) -> str:
    """A picture's description with everyone's looks after the first mention of their name.

    Looks in a sentence of their own get a person drawn twice. pictured are the people whose
    portraits go along as image 1, image 2 and so on.
    """
    numbers = {person.id: number for number, person in enumerate(pictured, 1)}
    for end, person in reversed(_mentions(scene, state)):
        looks = (person.looks or "").strip().rstrip(".")
        if not looks:
            continue
        if person.id in numbers:
            looks = f"the person in image {numbers[person.id]}, {looks}"
        scene = f"{scene[:end]} ({looks}){scene[end:]}"
    return scene


def cuts_previous_chapter(state: WorldState, chapters_dir: Path, story: str) -> bool:
    """Whether story, made by story_so_far, leaves out some or all of the previous chapter."""
    return bool(state.chapters) and prose(chapters_dir, state.chapters[-1]) not in story


def _latest_in_full(chapters: list[Chapter], chapters_dir: Path, budget: int) -> list[str]:
    """The previous chapter, cut to its ending if it is long, and those before it that fit whole."""
    *before, previous = chapters[-FULL_CHAPTERS:]
    whole = prose(chapters_dir, previous)
    text = _ending(whole, budget)
    latest = [f"Chapter {previous.number}: {previous.title}\n\n{text}" if text else shortened(_recap(previous), max(budget, SHORTEST_RECAP))]
    for chapter in reversed(before if text == whole else []):
        budget -= len(latest[0])
        text = prose(chapters_dir, chapter)
        if not text or len(text) > budget:
            break
        latest.insert(0, f"Chapter {chapter.number}: {chapter.title}\n\n{text}")
    return latest


def _people(state: WorldState, limit: int) -> list[str]:
    """One line per person, the most recently seen first."""
    lines = []
    for person in sorted(state.characters.values(), key=lambda person: person.last_seen or 0, reverse=True):
        line = _described(person, limit)
        if person.looks:
            line += f" Looks: {shortened(person.looks, limit // 6)}"
        if person.status:
            # People from older worlds don't say when they were seen.
            when = f"After chapter {person.last_seen}" if person.last_seen else "Now"
            line += f" {when}: {shortened(person.status, limit // 6)}"
        lines.append(line)
    return _that_fit(lines, limit)


def _places(state: WorldState, limit: int) -> list[str]:
    return _that_fit([_described(place, limit) for place in reversed(state.locations.values())], limit)


def known_people(state: WorldState, chapter: str, limit: int) -> str:
    """The names and looks of everyone in a chapter, and of the others if they fit, the most recently seen first."""
    here = {person.id for _, person in _mentions(chapter, state)}
    everyone = sorted(
        state.characters.values(), key=lambda person: (person.id in here, person.last_seen or 0), reverse=True
    )
    lines = [
        f"- {with_other_names(person)}" + (f". Looks: {shortened(person.looks, limit // 6)}" if person.looks else "")
        for person in everyone
    ]
    return "\n".join(_that_fit(lines, limit))


def known_places(state: WorldState, chapter: str, limit: int) -> str:
    text = chapter.casefold()
    everywhere = sorted(reversed(state.locations.values()), key=lambda place: place.name.casefold() not in text)
    return ", ".join(_that_fit([with_other_names(place) for place in everywhere], limit))


def _described(entry: Character | Location, limit: int) -> str:
    return f"- {with_other_names(entry)}: {shortened(entry.description or 'no description', limit // 6)}"


def shortened(text: str, limit: int) -> str:
    """The text, or as much of its start as fits."""
    if len(text) <= limit:
        return text
    part = text[:limit]
    start, _, word = part.rpartition(" ")
    return f"{start if start and len(word) < LONGEST_WORD else part}..."


def _that_fit(lines: list[str], limit: int) -> list[str]:
    chosen = []
    for line in lines:
        if len(line) < limit:
            chosen.append(line)
            limit -= len(line) + 1
    return chosen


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
        for paragraph in prose(chapters_dir, chapter).split("\n\n")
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


def prose(chapters_dir: Path, chapter: Chapter) -> str:
    """A saved chapter without its heading."""
    try:
        return without_title((chapters_dir / chapter.filename).read_text(encoding="utf-8"), chapter.title)
    except (OSError, UnicodeDecodeError):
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
    """The text, or as much of its end as fits. Nothing if that would say less than a summary."""
    if len(text) <= limit:
        return text
    return f"[...]\n\n{_last_part(text, limit)}" if limit >= SHORTEST_RECAP else ""


def without_middle(text: str, limit: int) -> str:
    """The text, or its first paragraphs and as much of its end as fits."""
    if len(text) <= limit:
        return text
    left_out = "[...]"
    start, used = [], len(left_out) + 2
    for paragraph in re.split(r"\n+", text):
        if used + len(paragraph) + 2 > limit // 3:
            break
        start.append(paragraph)
        used += len(paragraph) + 2
    return "\n\n".join([*start, left_out, _last_part(text, max(0, limit - used))])


def _last_part(text: str, limit: int) -> str:
    """The end of a text, from the start of a paragraph or at least of a word."""
    part = text[len(text) - limit :]
    # The last paragraphs can be a single line, or no more than the sign for another scene.
    for gap, most in (("\n", min(limit // 2, limit - SHORTEST_PART)), (" ", LONGEST_WORD)):
        cut_off, _, rest = part.partition(gap)
        if rest and len(cut_off) < most:
            return rest.strip()
    return part
