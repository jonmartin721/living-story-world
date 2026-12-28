"""Reading chapters aloud: how a chapter is split, the speech server and the recordings on disk."""

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from living_storyworld.exceptions import LivingStoryworldError
from living_storyworld.models import Chapter
from living_storyworld.narration import PART_LENGTH, sentence_starts, split_chapter, split_sentences
from living_storyworld.providers import discovery
from living_storyworld.providers.speech import SpeechProvider, is_recording
from living_storyworld.settings import UserSettings
from living_storyworld.webapp import app
from living_storyworld.world import save_world
from tests.conftest import LoadedPage

# What the test server sends before the text, as long as the start of a real recording
PLAIN, TIMED = b"ID3 plain ".ljust(50), b"ID3 timed ".ljust(50)


@pytest.mark.parametrize(
    "sentences",
    [
        ["The rain hit her face.", "She held steady."],
        ['"See?" he said softly.', '"It was never broken."'],
        ["Mr. Finch waved.", "Dr. J. Vell did not."],
        ["Was it Mr. Finch?", "It was."],
        ["She waited... and waited.", "Nothing\u2026", "Then a knock!"],
        ["\u201cStay here.\u201d", "\u2018Why?\u2019", "He left at 5.30 (or so.)", "7 lamps went out."],
        ["No end to it"],
        ["\u0647\u0644 \u062c\u0627\u0621\u061f", "\u0646\u0639\u0645."],
    ],
)
def test_sentences_are_split_where_they_end(sentences):
    assert split_sentences(" ".join(sentences)) == sentences


def test_chinese_and_japanese_sentences_need_no_space_between_them():
    assert split_sentences("\u4eca\u65e5\u3067\u3059\u3002\u300c\u884c\u3053\u3046\uff01\u300d\u3068\u8a00\u3063\u305f\u3002") == [
        "\u4eca\u65e5\u3067\u3059\u3002",
        "\u300c\u884c\u3053\u3046\uff01\u300d",
        "\u3068\u8a00\u3063\u305f\u3002",
    ]


def test_a_chapter_is_read_the_way_the_reader_shows_it():
    chapter = (
        '<!-- {"scene": "no"} -->\n# The First Row\n\nHollis _really_ ran.\nShe **fell**.\n\n***\n\n'
        "> Dear Hollis,\n>\n> [The lamp](http://x) is snake_case.\n>Yours\n\n- One \\* lamp\n"
    )
    assert [(part.paragraph, part.sentences) for part in split_chapter(chapter)] == [
        (0, ["Hollis really ran.", "She fell."]),
        (1, ["Dear Hollis,"]),
        (2, ["The lamp is snake_case.", "Yours"]),
        (3, ["One * lamp"]),
    ]


def test_long_paragraphs_are_read_in_parts():
    paragraph = " ".join(f"Sentence number {number} is here." for number in range(40))
    endless = ["long " * 100 + "end.", "a long time, " * 50 + "end.", "\u96e8" * 700]
    parts = split_chapter("\n\n".join([paragraph, "Short one.", *endless]))
    for number, text in ((0, paragraph), (2, endless[0]), (3, endless[1])):
        assert " ".join(part.text for part in parts if part.paragraph == number) == text
    assert all(len(part.text) <= PART_LENGTH for part in parts)
    assert len(split_chapter(f"{'a' * 149}. {'B' * 149}.")) == 2
    assert [part.sentences for part in parts if part.paragraph == 1] == [["Short one."]]
    assert all(part.text.endswith(("time,", "end.")) for part in parts if part.paragraph == 3)


def test_sentence_starts_come_from_the_words():
    sentences = ["It was 1912.", '"See?" he said.', "He left."]
    words = [("It", 0.3), ("was", 0.5), ("nineteen", 0.8), ("twelve", 1.1), (".", 1.4), ("See", 1.9), ("?", 2.1)]
    words += [("he", 2.3), ("said", 2.5), (".", 2.8), ("He", 3.1), ("left", 3.3)]
    assert sentence_starts(sentences, words) == [0.0, 1.9, 3.1]
    assert sentence_starts(["It was.", "1912.", "He left."], [*words[:5], *words[-2:]]) == [0.0, 0.8, 3.1]
    assert sentence_starts(["It was 1912.", "\u2026"], words[:5]) == [0.0, 0.8]
    assert sentence_starts(sentences, words[:5]) is None
    assert sentence_starts(sentences, []) is None


def test_words_are_not_found_inside_other_words():
    words = [("Only", 0.2), ("one", 0.5), ("lamp", 0.9), ("was", 1.3), ("gone", 1.6), ("One", 2.4), ("burned", 2.7)]
    assert sentence_starts(["Only 1 lamp was gone.", "One burned."], words) == [0.0, 2.4]


@pytest.fixture
def speech_server():
    """A Kokoro server. Set kokoro to False for another server with the standard API and nothing else."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, status=200):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            pages = {
                "/v1/audio/voices": {"voices": server.voices},
                "/v1/models": {"data": [{"id": "tts-1", "owned_by": "kokoro"}]} if server.kokoro else server.models,
            }
            self.send(pages.get(self.path) or {}, 200 if pages.get(self.path) else 404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.requests.append((self.path, body))
            server.on_request()
            if self.path == server.silent:
                time.sleep(0.3)
            if server.fails:
                self.send({"detail": {"message": "Voice not found"}}, 400)
            elif server.answer:
                self.send(server.answer)
            elif self.path == "/v1/audio/speech":
                self.send(PLAIN + body["input"].encode())
            elif self.path == "/dev/phonemize" and server.sounds:
                self.send({"phonemes": server.sounds[body["text"]]})
            elif self.path == "/dev/captioned_speech" and server.kokoro:
                words = [{"word": word, "start_time": second} for second, word in enumerate(body["input"].split())]
                audio = base64.b64encode(TIMED + body["input"].encode()).decode()
                self.send({"audio": audio, "timestamps": words})
            else:
                self.send({}, 404)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    server.requests, server.kokoro, server.fails, server.models = [], True, False, None
    server.on_request, server.sounds, server.silent, server.answer = lambda: None, {}, "", None
    server.voices = [{"id": id} for id in ("bm_george", "af_bella", "af_v0bella", "af_heart", "zz_other")]
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


class TestSpeechServer:
    def test_kokoro_voices_have_names_and_the_best_one_is_first(self, speech_server):
        found = SpeechProvider(speech_server.url).read_server()
        assert found.name == "Kokoro"
        assert [(voice.id, voice.name, voice.group) for voice in found.voices] == [
            ("af_heart", "Heart", "American English, female"),
            ("af_bella", "Bella", "American English, female"),
            ("bm_george", "George", "British English, male"),
        ]

    @pytest.mark.parametrize("models", [None, {"models": []}, {"data": [{"id": "tts-1"}]}])
    def test_other_servers_list_their_voices_as_they_are(self, speech_server, models):
        speech_server.kokoro, speech_server.voices, speech_server.models = False, ["alloy", "echo"], models
        found = SpeechProvider(speech_server.url).read_server()
        assert found.name == "Speech server" and [voice.id for voice in found.voices] == ["alloy", "echo"]

    def test_uses_the_standard_api_when_words_cannot_be_timed(self, speech_server):
        assert SpeechProvider(speech_server.url).speak("Hi there.", "af_heart").words == [("Hi", 0.0), ("there.", 1.0)]
        speech_server.kokoro = False
        speech = SpeechProvider(speech_server.url).speak("Hi there.", "af_heart")
        assert speech.audio == PLAIN + b"Hi there." and speech.words == []
        assert not is_recording(b"ID3") and not is_recording(b"RIFF".ljust(44))

    def test_american_voices_say_the_end_of_written(self, speech_server):
        text = "It was written. Martin's captain said ‘certain’, and the ten of them had written it on cotton"
        provider = SpeechProvider(speech_server.url)
        assert provider.speak(text, "af_heart").audio == TIMED + text.encode()  # It can't spell them out.
        speech_server.sounds = {"written": "ɹˈɪtn", "certain": "sˈɜɹtᵊn", "cotton": "kˈɑtn"}
        assert provider.speak(text, "bm_george").audio == TIMED + text.encode()
        spelled = text.replace("written.", "[written](/ɹˈɪtᵊn/).").replace("on cotton", "on [cotton](/kˈɑtᵊn/)")
        assert provider.speak(text, "af_heart").audio == TIMED + spelled.encode()

    def test_reads_on_without_a_pronunciation_that_takes_too_long(self, speech_server):
        speech_server.silent = "/dev/phonemize"
        provider = SpeechProvider(speech_server.url)
        request = provider._request
        provider._request = lambda url, body=None, timeout=None: request(url, body, timeout=timeout and 0.1)
        assert provider.speak("It was written.", "af_heart").audio == TIMED + b"It was written."

    def test_errors_name_the_cause(self, speech_server):
        speech_server.fails = True
        with pytest.raises(LivingStoryworldError, match="Voice not found"):
            SpeechProvider(speech_server.url).speak("Hi.", "nobody")
        with pytest.raises(LivingStoryworldError, match="No speech server is answering"):
            SpeechProvider("http://127.0.0.1:9/v1").speak("Hi.", "nobody")

    def test_settings_find_it_and_check_an_address(self, speech_server, monkeypatch):
        for name, value in (("OLLAMA_PORT", 9), ("LOCAL_PORTS", ()), ("COMFYUI_PORTS", ())):
            monkeypatch.setattr(discovery, name, value)
        monkeypatch.setattr(discovery, "KOKORO_PORT", speech_server.server_port)
        off = {name: "http://127.0.0.1:9/v1" for name in ("ollama_base_url", "local_base_url", "speech_base_url")}
        settings = UserSettings(**off, comfyui_base_url="http://127.0.0.1:9")
        monkeypatch.setattr("living_storyworld.api.settings.load_user_settings", lambda: settings)
        client = TestClient(app)
        assert [found["base_url"] for found in client.get("/api/settings/local-servers").json()["speech"]] == [
            speech_server.url
        ]
        check = lambda url: client.post("/api/settings/speech", json={"provider": "speech", "base_url": url})  # noqa: E731
        assert check(speech_server.url).json()["voices"][0]["id"] == "af_heart"
        assert "No speech server is answering" in check("http://127.0.0.1:9").json()["detail"]
        assert check("http://example.com").status_code == 400


class TestNarrationApi:
    @pytest.fixture
    def settings(self, speech_server, monkeypatch):
        settings = UserSettings(speech_base_url=speech_server.url)
        monkeypatch.setattr("living_storyworld.api.narration.load_user_settings", lambda: settings)
        return settings

    @pytest.fixture
    def chapter(self, stored_world, settings, monkeypatch):
        cfg, state, base = stored_world
        monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
        state.chapters = [Chapter(number=1, title="One", filename="one.md")]
        save_world(cfg.slug, cfg, state)
        path = base / "chapters" / "one.md"
        path.write_text("# One\n\nFirst one. Second one.\n\nThe end.", "utf-8")
        return path

    @staticmethod
    def speak(index):
        return TestClient(app).post(f"/api/worlds/harbor/narration/one.md/{index}")

    def recordings(self, chapter):
        return sorted(path.suffix for path in (chapter.parent.parent / "media/narration/one").iterdir())

    def test_reads_each_part_once(self, chapter, speech_server):
        parts = TestClient(app).get("/api/worlds/harbor/narration/one.md").json()["parts"]
        assert parts == [
            {"paragraph": 0, "sentences": ["First one.", "Second one."]},
            {"paragraph": 1, "sentences": ["The end."]},
        ]
        first, again = self.speak(0).json(), self.speak(0).json()
        assert first == again and first["starts"] == [0.0, 2.0] and len(speech_server.requests) == 1
        assert first["audio"].startswith("/worlds/harbor/media/narration/one/")
        recording = chapter.parent.parent / first["audio"].removeprefix("/worlds/harbor/")
        assert recording.read_bytes() == TIMED + b"First one. Second one."
        assert speech_server.requests[0][1]["voice"] == "af_heart"
        speech_server.shutdown()
        speech_server.server_close()
        assert self.speak(0).json() == first

    def test_an_answer_that_is_not_a_recording_is_not_kept(self, chapter, speech_server):
        speech_server.kokoro, speech_server.answer = False, b"temporarily unavailable"
        assert "not with a recording" in self.speak(0).json()["detail"]
        speech_server.answer = None
        recording = chapter.parent.parent / self.speak(0).json()["audio"].removeprefix("/worlds/harbor/")
        assert recording.read_bytes().startswith(b"ID3")
        recording.write_bytes(b"temporarily unavailable")  # Kept by an earlier version
        self.speak(0)
        assert recording.read_bytes().startswith(b"ID3")

    def test_the_whole_chapter_is_read_in_one_voice(self, chapter, speech_server):
        speech_server.kokoro, speech_server.voices = False, ["alloy", "echo"]
        self.speak(0)
        speech_server.voices.reverse()
        self.speak(1)
        assert [body["voice"] for _, body in speech_server.requests] == ["alloy", "alloy"]
        speech_server.voices.remove("alloy")
        chapter.write_text("# One\n\nFirst one. Second one.\n\nAnother end.", "utf-8")
        self.speak(1)
        assert speech_server.requests[-1][1]["voice"] == "echo"

    def test_plays_a_sample_of_a_voice(self, settings, speech_server, monkeypatch):
        monkeypatch.setattr("living_storyworld.api.settings.load_user_settings", lambda: settings)
        sample = TestClient(app).get("/api/settings/speech/sample?voice=bm_george")
        assert sample.headers["content-type"] == "audio/mpeg" and b"kettle" in sample.content
        assert speech_server.requests[-1][1]["voice"] == "bm_george"
        speech_server.fails = True
        failed = TestClient(app).get("/api/settings/speech/sample?voice=nobody")
        assert failed.status_code == 502 and "Voice not found" in failed.json()["detail"]

    def test_a_new_voice_or_text_replaces_old_recordings(self, chapter, settings, speech_server):
        self.speak(0), self.speak(1)
        assert self.recordings(chapter) == [".json", ".json", ".mp3", ".mp3"]
        settings.speech_voice = "bm_george"
        self.speak(1)
        assert self.recordings(chapter) == [".json", ".mp3"] and speech_server.requests[-1][1]["voice"] == "bm_george"
        chapter.write_text("A new start.", "utf-8")
        self.speak(0)
        assert self.recordings(chapter) == [".json", ".mp3"]

    def test_failures_are_reported_and_leave_nothing_behind(self, chapter, speech_server):
        speech_server.fails = True
        response = self.speak(0)
        assert response.status_code == 502 and "Voice not found" in response.json()["detail"]
        assert not (chapter.parent.parent / "media/narration").exists()
        assert self.speak(5).status_code == 404 and self.speak(-1).status_code == 404
        assert TestClient(app).get("/api/worlds/harbor/narration/two.md").status_code == 404
        assert TestClient(app).get("/api/worlds/harbor/narration/..%5Cconfig.json").status_code == 422

    def test_deleting_the_chapter_while_it_is_read_leaves_no_recordings(self, chapter, speech_server):
        self.speak(0)
        speech_server.on_request = lambda: LoadedPage(app).delete("/api/worlds/harbor/chapters/1")
        assert "This chapter was deleted" in self.speak(1).json()["detail"]
        assert not chapter.exists() and not list((chapter.parent.parent / "media/narration").iterdir())
