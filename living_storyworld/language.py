"""Guesses the language of a story, which e-readers need for reading aloud and for hyphens."""

import re

# Letters that only one language has come before the ones it shares.
SCRIPTS = {
    "ja": "\u3040-\u30ff",
    "ko": "\uac00-\ud7a3",
    "zh": "\u4e00-\u9fff",
    "th": "\u0e00-\u0e7f",
    "hi": "\u0900-\u097f",
    "he": "\u0590-\u05ff",
    "ur": "\u0679\u0688\u0691\u06ba\u06d2",
    "fa": "\u067e\u0686\u0698\u06af",
    "ar": "\u0600-\u06ff",
    "el": "\u0370-\u03ff",
    "uk": "\u0454\u0456\u0457\u0491",
    "ru": "\u0400-\u04ff",
}
COMMON_WORDS = {
    "en": "the and was of his her she with that had",
    "fr": "le les des et une est dans elle qui pas",
    "de": "der die und das nicht ein ist sie mit den",
    "es": "el los las y que una con por del como",
    "it": "il che di non una per gli della sono era",
    "pt": "o os e que uma com n\u00e3o para do da",
    "nl": "het een van en niet zijn haar dat met voor",
    "pl": "si\u0119 nie na jest to z \u017ce do by\u0142 by\u0142a",
}
RIGHT_TO_LEFT = {"ar", "fa", "he", "ur"}


def language_of(text: str) -> str:
    """The code of the language most of a text is in. English when nothing gives it away."""
    text = text[:20_000].lower()
    letters = len(re.findall(r"[^\W\d_]", text))
    for language, characters in SCRIPTS.items():
        # A letter that only one language has is not in every word.
        enough = letters / (4 if "-" in characters else 200)
        if len(re.findall(f"[{characters}]", text)) > enough:
            return language
    words = re.findall(r"[^\W\d_]+", text)
    counts = {language: sum(map(words.count, common.split())) for language, common in COMMON_WORDS.items()}
    return max(counts, key=lambda language: counts[language])
