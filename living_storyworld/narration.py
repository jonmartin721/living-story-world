"""Reads chapters aloud, a few sentences at a time."""

from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock
from typing import Optional

from .exceptions import LivingStoryworldError
from .models import WorldState
from .providers.speech import SpeechProvider
from .settings import UserSettings
from .storage import read_json, write_bytes, write_json

# Long enough for a natural reading, and short enough that the first one is ready in a second or two.
PART_LENGTH = 300

ABBREVIATIONS = ("mr", "mrs", "ms", "dr", "st", "prof", "capt", "lt", "sgt", "rev", "jr", "sr", "vs")
WORD = re.compile(r"\w+(?:['\u2019-]\w+)*")
SENTENCE_END = re.compile(r"""[.!?\u2026]+["'\u201d\u2019)\]]*\s+(?=[^a-z\s])""")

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
        last_word = re.search(r"(\w+)\.\s*$", paragraph[start : end.end()])
        if last_word and (last_word[1].lower() in ABBREVIATIONS or re.fullmatch(r"[A-Z]", last_word[1])):
            continue
        sentences.append(paragraph[start : end.end()].strip())
        start = end.end()
    return [*sentences, paragraph[start:].strip()] if paragraph[start:].strip() else sentences


def _paragraphs(markdown: str) -> list[str]:
    """The text of each paragraph as the reader shows it, without the chapter title."""
    text = re.sub(r"<!--.*?-->", "", markdown, flags=re.DOTALL).replace("\r\n", "\n").strip()
    text = re.sub(r"\A#{1,3} [^\n]+\n*", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^(?: {0,3}>[ \t]?)+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^ {0,3}(?:#{1,6}|[-*+]|\d+\.) +", "", text, flags=re.MULTILINE)
    text = re.sub(r"\\(?=[^\w\s])", "", re.sub(r"(?<!\\)(?:\*+|`+|(?<!\w)_+|_+(?!\w))", "", text))
    paragraphs = (" ".join(paragraph.split()) for paragraph in re.split(r"\n\s*\n", text))
    # Leaves out the lines between scenes, which have nothing to say.
    return [paragraph for paragraph in paragraphs if re.search(r"\w", paragraph)]


def split_chapter(markdown: str) -> list[Part]:
    parts: list[Part] = []
    for index, paragraph in enumerate(_paragraphs(markdown)):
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


def choose_voice(settings: UserSettings) -> str:
    """The voice from Settings, or the first one the server has."""
    if settings.speech_voice:
        return settings.speech_voice
    voices = SpeechProvider(settings.speech_base_url, timeout=8).read_server().voices
    return voices[0].id if voices else ""


def read_sample(settings: UserSettings, voice: str) -> bytes:
    """A short recording in one voice."""
    with _speaking:
        return SpeechProvider(settings.speech_base_url).speak(SAMPLE, voice or choose_voice(settings)).audio


def narration_dir(base_dir: Path, filename: str) -> Path:
    return base_dir / "media" / "narration" / Path(filename).stem


def speak_part(base_dir: Path, filename: str, parts: list[Part], index: int, settings: UserSettings) -> SpokenPart:
    """Read one part aloud, or find the recording of it."""
    folder = narration_dir(base_dir, filename)
    reader = f"{settings.speech_base_url}\n{settings.speech_voice}"
    names = [hashlib.sha256(f"{reader}\n{part.text}".encode()).hexdigest()[:16] for part in parts]
    audio, details = folder / f"{names[index]}.mp3", folder / f"{names[index]}.json"
    if not audio.exists():
        with _speaking:
            if not audio.exists():
                voice = choose_voice(settings)
                speech = SpeechProvider(settings.speech_base_url).speak(parts[index].text, voice)
                if not (base_dir / "chapters" / filename).exists():
                    raise LivingStoryworldError("This chapter was deleted")
                write_json(details, {"starts": sentence_starts(parts[index].sentences, speech.words)})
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
