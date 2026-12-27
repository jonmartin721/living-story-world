"""Reads chapters aloud, a few sentences at a time."""

from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock
from typing import Iterator, Optional

from .chapter_text import CLOSING_MARKS, WIDE_ENDING, ends_with_abbreviation, paragraphs
from .exceptions import LivingStoryworldError
from .models import WorldState
from .providers.speech import SpeechProvider, is_recording
from .settings import UserSettings
from .storage import read_json, write_bytes, write_json

# Long enough for a natural reading, and short enough that the first one is ready in a second or two.
PART_LENGTH = 300

WORD = re.compile(r"\w+(?:['\u2019-]\w+)*")
SENTENCE_END = re.compile(rf"[.!?\u2026\u061f\u06d4\u0964]+[{CLOSING_MARKS}]*\s+(?=[^a-z\s])|{WIDE_ENDING}\s*")
PAUSE = re.compile(r"[,;:\u2014\u060c\u061b]\s+|[\u3001\uff0c\uff1b\uff1a]")

SAMPLE = '"The kettle is still warm," she said. Somebody had been here, and not long ago.'

# A speech server reads one text at a time.
_speaking = Lock()


@dataclass
class Part:
    paragraph: int
    sentences: list[str]

    @property
    def text(self) -> str:
        return " ".join(self.sentences)


@dataclass
class SpokenPart:
    file: str
    # The second each sentence starts at. None when the server does not time its words.
    starts: Optional[list[float]]


def split_sentences(paragraph: str) -> list[str]:
    sentences, start = [], 0
    for end in SENTENCE_END.finditer(paragraph):
        if ends_with_abbreviation(paragraph[start : end.end()]):
            continue
        sentences.append(paragraph[start : end.end()].strip())
        start = end.end()
    if paragraph[start:].strip():
        sentences.append(paragraph[start:].strip())
    return [piece for sentence in sentences for piece in _pieces(sentence)]


def _pieces(sentence: str) -> Iterator[str]:
    """A sentence that is too long to be read at once, split at its pauses or else between words."""
    while len(sentence) > PART_LENGTH:
        start = sentence[:PART_LENGTH]
        pauses = [pause.end() for pause in PAUSE.finditer(start) if pause.end() > PART_LENGTH // 3]
        spaces = [space.end() for space in re.finditer(r"\s+", start)]
        end = (pauses or spaces or [PART_LENGTH])[-1]
        yield sentence[:end].strip()
        sentence = sentence[end:].strip()
    yield sentence


def split_chapter(markdown: str) -> list[Part]:
    parts: list[Part] = []
    for index, paragraph in enumerate(paragraphs(markdown)):
        first = True
        for sentence in split_sentences(paragraph):
            if first or len(parts[-1].text) + len(sentence) > PART_LENGTH:
                parts.append(Part(index, []))
            parts[-1].sentences.append(sentence)
            first = False
    return parts


def sentence_starts(sentences: list[str], words: list[tuple[str, float]]) -> Optional[list[float]]:
    """When each sentence starts, from the words the server timed."""
    written = [(word, index) for index, sentence in enumerate(sentences) for word in WORD.findall(sentence.lower())]
    spoken = [word.strip().lower() for word, _ in words]
    # Numbers are timed the way they are spoken, so the two do not match word for word.
    matcher = SequenceMatcher(None, [word for word, _ in written], spoken, autojunk=False)
    # The first and the last spoken word of each sentence.
    found: dict[int, tuple[int, int]] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            index, number = written[block.a + offset][1], block.b + offset
            found[index] = (found.get(index, (number,))[0], number)
    if len(found) * 2 < len(sentences) or not found:
        return None
    starts, reached = [], -1
    for index in range(len(sentences)):
        # A sentence without a known word starts after the one before it.
        first, reached = found.get(index, (min(reached + 1, len(words) - 1), reached))
        starts.append(words[first][1])
    return [0.0, *starts[1:]]


def choose_voice(settings: UserSettings, before: str = "") -> str:
    """The voice from Settings, or else the one used before or the first one the server has."""
    if settings.speech_voice:
        return settings.speech_voice
    voices = [voice.id for voice in SpeechProvider(settings.speech_base_url, timeout=8).read_server().voices]
    return before if before in voices else next(iter(voices), "")


def read_sample(settings: UserSettings, voice: str) -> bytes:
    """A short recording in one voice."""
    with _speaking:
        return SpeechProvider(settings.speech_base_url).speak(SAMPLE, voice or choose_voice(settings)).audio


def narration_dir(base_dir: Path, filename: str) -> Path:
    return base_dir / "media" / "narration" / Path(filename).stem


def _is_recorded(audio: Path) -> bool:
    try:
        with audio.open("rb") as file:
            return is_recording(file.read(4))
    except OSError:
        return False


def speak_part(base_dir: Path, filename: str, parts: list[Part], index: int, settings: UserSettings) -> SpokenPart:
    """Read one part aloud, or find the recording of it."""
    folder = narration_dir(base_dir, filename)
    reader = f"{settings.speech_base_url}\n{settings.speech_voice}"
    names = [hashlib.sha256(f"{reader}\n{part.text}".encode()).hexdigest()[:16] for part in parts]
    audio, details = folder / f"{names[index]}.mp3", folder / f"{names[index]}.json"
    if not _is_recorded(audio):
        with _speaking:
            if not _is_recorded(audio):
                # Servers can list their voices in another order the next time.
                known = (read_json(folder / f"{name}.json") or {} for name in names)
                voice = choose_voice(settings, before=next((part["voice"] for part in known if "voice" in part), ""))
                speech = SpeechProvider(settings.speech_base_url).speak(parts[index].text, voice)
                if not (base_dir / "chapters" / filename).exists():
                    raise LivingStoryworldError("This chapter was deleted")
                # Not base_dir: the world may have been deleted meanwhile.
                for parent in (base_dir / "media", folder.parent, folder):
                    parent.mkdir(exist_ok=True)
                write_json(details, {"voice": voice, "starts": sentence_starts(parts[index].sentences, speech.words)})
                write_bytes(audio, speech.audio)
                for path in folder.iterdir():
                    if path.stem not in names:
                        path.unlink()
    return SpokenPart(audio.name, (read_json(details) or {}).get("starts"))


def delete_unused_narration(base_dir: Path, state: WorldState) -> None:
    used = {narration_dir(base_dir, chapter.filename) for chapter in state.chapters}
    for folder in (base_dir / "media" / "narration").glob("*"):
        if folder not in used:
            shutil.rmtree(folder, ignore_errors=True)
