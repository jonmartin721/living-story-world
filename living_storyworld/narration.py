"""Reads chapters aloud, a few sentences at a time."""

from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Optional

from .providers.speech import SpeechProvider
from .settings import UserSettings
from .storage import read_json, write_bytes, write_json

# Long enough for a natural reading, and short enough that the first one is ready in a second or two.
PART_LENGTH = 300

ABBREVIATIONS = ("mr", "mrs", "ms", "dr", "st", "prof", "capt", "lt", "sgt", "rev", "jr", "sr", "vs")
SENTENCE_END = re.compile(r"""[.!?\u2026]+["'\u201d\u2019)\]]*\s+(?=[^a-z\s])""")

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
    text = re.sub(r"^ {0,3}(?:#{1,6}|>|[-*+]|\d+\.) +", "", text, flags=re.MULTILINE)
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
    text = " ".join(sentences).lower()
    starts: list[Optional[float]] = [None] * len(sentences)
    ends, total = [], 0
    for sentence in sentences:
        total += len(sentence) + 1
        ends.append(total)
    position = 0
    for word, second in words:
        # Numbers are timed the way they are spoken, so not every word is in the text.
        found = text.find(word.strip().lower(), position, position + 60)
        if found < 0 or not re.search(r"\w", word):
            continue
        position = found + len(word.strip())
        index = next(index for index, end in enumerate(ends) if found < end)
        if starts[index] is None:
            starts[index] = second
    if starts[0] is not None:
        starts[0] = 0.0
    known = [start for start in starts if start is not None]
    return known if len(known) == len(sentences) else None


def choose_voice(settings: UserSettings) -> str:
    """The voice from Settings, or the first one the server has."""
    if settings.speech_voice:
        return settings.speech_voice
    voices = SpeechProvider(settings.speech_base_url, timeout=8).read_server().voices
    return voices[0].id if voices else ""


def narration_dir(base_dir: Path, chapter: int) -> Path:
    return base_dir / "media" / "narration" / f"{chapter:04d}"


def speak_part(base_dir: Path, chapter: int, parts: list[Part], index: int, settings: UserSettings) -> SpokenPart:
    """Read one part aloud, or find the recording of it."""
    voice = choose_voice(settings)
    folder = narration_dir(base_dir, chapter)
    names = [hashlib.sha256(f"{voice}\n{part.text}".encode()).hexdigest()[:16] for part in parts]
    audio, details = folder / f"{names[index]}.mp3", folder / f"{names[index]}.json"
    with _speaking:
        if not audio.exists():
            speech = SpeechProvider(settings.speech_base_url).speak(parts[index].text, voice)
            write_json(details, {"starts": sentence_starts(parts[index].sentences, speech.words)})
            write_bytes(audio, speech.audio)
            for path in folder.iterdir():
                if path.stem not in names:
                    path.unlink()
        return SpokenPart(audio.name, (read_json(details) or {}).get("starts"))


def delete_narration(base_dir: Path, chapter: int) -> None:
    shutil.rmtree(narration_dir(base_dir, chapter), ignore_errors=True)
