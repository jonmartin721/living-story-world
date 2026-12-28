"""Speech servers with OpenAI's speech API and a list of voices, such as Kokoro."""

import base64
import binascii
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Union

import requests

from ..exceptions import LivingStoryworldError, error_details
from .local import validate_local_url

logger = logging.getLogger(__name__)

BEST_KOKORO_VOICE = "af_heart"
# The first letter of a Kokoro voice is its language and the second one its gender.
KOKORO_LANGUAGES = {
    "a": "American English",
    "b": "British English",
    "e": "Spanish",
    "f": "French",
    "h": "Hindi",
    "i": "Italian",
    "j": "Japanese",
    "p": "Portuguese",
    "z": "Chinese",
}
KOKORO_GENDERS = {"f": "female", "m": "male"}
# Words such as "written" and "button" before a pause.
TN_WORD = re.compile(r"""\b[a-z]*t(?:en|on|ain|in|an)\b(?=[.,;:!?…—"”)]|['’](?!\w)|\s*$)""", re.IGNORECASE)


@dataclass
class Voice:
    id: str
    name: str
    group: str = ""


@dataclass
class SpeechServer:
    name: str
    base_url: str
    voices: list[Voice]


@dataclass
class Speech:
    audio: bytes
    # Each word and the second it starts at. Empty when the server does not say.
    words: list[tuple[str, float]] = field(default_factory=list)


# In bytes, the longest one, which is that of a WAV file. There is no sound in it.
HEADER = 44


def is_recording(data: bytes) -> bool:
    """Whether data begins like a sound file. Some servers send another kind than the one they are asked for."""
    known = data.startswith((b"ID3", b"RIFF", b"OggS", b"fLaC")) or (data[:1] == b"\xff" and data[1:2] >= b"\xe0")
    return known and len(data) > HEADER


def _kokoro_voice(voice_id: str) -> Optional[Voice]:
    kind, _, name = voice_id.partition("_")
    if len(kind) != 2 or kind[0] not in KOKORO_LANGUAGES or kind[1] not in KOKORO_GENDERS or not name:
        return None
    return Voice(voice_id, name.replace("_", " ").title(), f"{KOKORO_LANGUAGES[kind[0]]}, {KOKORO_GENDERS[kind[1]]}")


class SpeechProvider:
    def __init__(self, base_url: str, timeout: Union[float, tuple[float, float]] = (8, 300)):
        self.base_url = validate_local_url(base_url)
        self.timeout = timeout
        self._kokoro_url = f"{self.base_url.removesuffix('/v1')}/dev"

    def _request(self, url: str, body: Optional[dict] = None, *, timeout: Optional[float] = None) -> requests.Response:
        response = requests.request(
            "POST" if body else "GET", url, json=body, timeout=timeout or self.timeout, allow_redirects=False
        )
        response.raise_for_status()
        return response

    def _is_kokoro(self) -> bool:
        try:
            listed = self._request(f"{self.base_url}/models").json()["data"]
            return any(model["owned_by"] == "kokoro" for model in listed)
        except (KeyError, TypeError, requests.HTTPError, requests.JSONDecodeError):
            # Other servers may not list their models, or list them another way.
            return False

    def read_server(self) -> SpeechServer:
        try:
            listed = self._request(f"{self.base_url}/audio/voices").json()["voices"]
            ids = [voice if isinstance(voice, str) else voice["id"] for voice in listed]
            kokoro = self._is_kokoro()
        except (KeyError, TypeError, AttributeError, requests.JSONDecodeError) as exc:
            raise LivingStoryworldError(f"There is no speech server at {self.base_url}") from exc
        except requests.RequestException as exc:
            raise self.explain(exc) from exc
        if not kokoro:
            return SpeechServer("Speech server", self.base_url, [Voice(voice, voice) for voice in ids])
        # Kokoro also lists the voices of its first version, which newer ones replaced.
        voices = [voice for voice in map(_kokoro_voice, ids) if voice and not voice.name.startswith("V0")]
        return SpeechServer(
            "Kokoro", self.base_url, sorted(voices, key=lambda voice: (voice.id != BEST_KOKORO_VOICE, voice.group))
        )

    def speak(self, text: str, voice: str) -> Speech:
        """Read text aloud as MP3."""
        speech = self._speak(text, voice)
        if not is_recording(speech.audio):
            raise LivingStoryworldError("The speech server answered, but not with a recording")
        return speech

    def _speak(self, text: str, voice: str) -> Speech:
        request: dict[str, Any] = {"input": text, "voice": voice, "response_format": "mp3", "stream": False}
        try:
            if _kokoro_voice(voice):
                try:
                    return self._speak_with_words({"model": "kokoro", **request})
                except (requests.HTTPError, requests.JSONDecodeError, KeyError, TypeError, binascii.Error) as exc:
                    # Other Kokoro servers only have the standard API, which does not time the words.
                    logger.debug("No word times from %s: %s", self.base_url, exc)
            return Speech(self._request(f"{self.base_url}/audio/speech", {"model": "tts-1", **request}).content)
        except requests.RequestException as exc:
            raise self.explain(exc) from exc

    def _spell_out(self, text: str) -> str:
        """Have Kokoro say the n of words like "written", which its American dictionary spells without a vowel."""

        def spell(match: re.Match) -> str:
            word = match[0]
            reply = self._request(
                f"{self._kokoro_url}/phonemize", {"text": word, "language": "a"}, timeout=5
            ).json()
            sounds = reply["phonemes"]
            return f"[{word}](/{sounds[:-1]}ᵊn/)" if sounds.endswith("tn") else word

        try:
            return TN_WORD.sub(spell, text)
        except (requests.RequestException, KeyError, TypeError) as exc:
            logger.debug("No pronunciations from %s: %s", self.base_url, exc)
            return text

    def _speak_with_words(self, request: dict) -> Speech:
        if request["voice"].startswith("a"):
            request["input"] = self._spell_out(request["input"])
        reply = self._request(f"{self._kokoro_url}/captioned_speech", request).json()
        words = [(word["word"], float(word["start_time"])) for word in reply["timestamps"]]
        return Speech(base64.b64decode(reply["audio"], validate=True), words)

    def explain(self, error: requests.RequestException) -> LivingStoryworldError:
        # Checked first: a connection that times out counts as both.
        if isinstance(error, requests.ConnectionError):
            return LivingStoryworldError(f"No speech server is answering at {self.base_url}")
        if isinstance(error, requests.Timeout):
            return LivingStoryworldError("The speech server took too long to answer")
        return LivingStoryworldError(f"The speech server reported an error: {error_details(error) or error}")
