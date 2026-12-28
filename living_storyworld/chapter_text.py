"""The text of a chapter file, without its markup."""

from __future__ import annotations

import re

# What can follow the last point of a sentence.
CLOSING_MARKS = "*_\"')\\]\u2019\u201d\u300b\u300d\u300f\uff09"
# Chinese and Japanese have nothing between a sentence and the next one.
WIDE_ENDING = rf"[\u3002\uff01\uff1f\uff61]+[{CLOSING_MARKS}]*"
ABBREVIATIONS = ("mr", "mrs", "ms", "dr", "st", "prof", "capt", "lt", "sgt", "rev", "jr", "sr", "vs")


def without_comments(markdown: str) -> str:
    """Older chapters start with their notes in an HTML comment."""
    return re.sub(r"<!--.*?-->", "", markdown, flags=re.DOTALL)


def ends_with_abbreviation(text: str) -> bool:
    """Whether the last point is part of a title or an initial, as in "Mr." or "J."."""
    last_word = re.search(r"(\w+)\.\s*$", text[-20:])
    return bool(last_word and (last_word[1].lower() in ABBREVIATIONS or re.fullmatch(r"[A-Z]", last_word[1])))


def paragraphs(markdown: str) -> list[str]:
    """The text of each paragraph as the reader shows it, without the chapter title."""
    text = without_comments(markdown).replace("\r\n", "\n").strip()
    text = re.sub(r"\A#{1,3} [^\n]+\n*", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^(?: {0,3}>[ \t]?)+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^ {0,3}(?:#{1,6}|[-*+]|\d+\.) +", "", text, flags=re.MULTILINE)
    text = re.sub(r"\\(?=[^\w\s])", "", re.sub(r"(?<!\\)(?:\*+|`+|(?<!\w)_+|_+(?!\w))", "", text))
    found = (" ".join(paragraph.split()) for paragraph in re.split(r"\n\s*\n", text))
    # Leaves out the lines between scenes, which have nothing to say.
    return [paragraph for paragraph in found if re.search(r"\w", paragraph)]
