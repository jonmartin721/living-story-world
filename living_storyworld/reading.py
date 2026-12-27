"""Where the reader is in a world."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .chapter_text import paragraphs
from .models import WorldState
from .storage import read_json, read_text, write_json

WORDS_PER_MINUTE = 230
# From here on, a chapter counts as read.
FINISHED = 0.97


@dataclass
class Reading:
    chapter: int
    place: float  # How much of the chapter is read, from 0 to 1
    at: str  # ISO time
    latest: int  # The latest chapter there was at that time


def load_reading(base_dir: Path) -> Optional[Reading]:
    """The saved place, or None if there is none or it makes no sense."""
    try:
        reading = Reading(**read_json(base_dir / "reading.json"))
        # Browsers read fewer kinds of dates than Python does.
        reading = replace(reading, at=_iso(datetime.fromisoformat(reading.at)))
        return reading if 0 <= reading.place <= 1 and reading.chapter + reading.latest >= 0 else None
    except (OSError, OverflowError, TypeError, ValueError):
        return None


def _iso(time: datetime) -> str:
    return time.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def resume(base_dir: Path, state: WorldState) -> Optional[tuple[int, float]]:
    """The chapter to continue with and the place in it."""
    if not state.chapters:
        return None
    numbers = [chapter.number for chapter in state.chapters]
    reading = load_reading(base_dir)
    if reading is None or reading.chapter not in numbers:
        return numbers[0], 0.0
    if reading.place >= FINISHED and reading.chapter != numbers[-1]:
        return numbers[numbers.index(reading.chapter) + 1], 0.0
    return reading.chapter, reading.place


def save_reading(base_dir: Path, state: WorldState, chapter: int, place: float) -> None:
    latest = state.chapters[-1].number if state.chapters else 0
    write_json(base_dir / "reading.json", asdict(Reading(chapter, place, _iso(datetime.now()), latest)))


def words_in(base_dir: Path, filename: str) -> int:
    try:
        text = read_text(base_dir / "chapters" / filename)
    except (OSError, UnicodeDecodeError):
        return 0
    return sum(len(paragraph.split()) for paragraph in paragraphs(text))


def minutes(words: float) -> int:
    return math.ceil(words / WORDS_PER_MINUTE)
