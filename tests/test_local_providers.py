import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from living_storyworld.exceptions import GenerationStopped, LivingStoryworldError
from living_storyworld.providers.local import LocalProvider, OllamaProvider, validate_local_url
from living_storyworld.settings import (
    UserSettings,
    get_api_key_for_provider,
    get_available_text_providers,
)
from living_storyworld.webapp import app


@pytest.fixture
def model_server(request):
    requests = []
    required_key = getattr(request, "param", None)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, status=200):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def stream(self, lines):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for line in lines:
                self.wfile.write(line.encode())
                self.wfile.flush()

        def authorized(self):
            if (
                required_key
                and self.headers.get("Authorization") != f"Bearer {required_key}"
            ):
                self.send({"error": {"message": "Unauthorized"}}, status=401)
                return False
            return True

        def do_GET(self):
            if not self.authorized():
                return
            requests.append((self.path, None))
            self.send(
                {
                    "object": "list",
                    "data": [
                        {"id": "installed-model", "object": "model"},
                        {"id": "remote:cloud", "object": "model"},
                    ],
                }
            )

        def do_POST(self):
            if not self.authorized():
                return
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            if body["model"] == "no-schema" and "response_format" in body:
                self.send({"error": {"message": "response_format is not supported"}}, status=400)
                return
            if body["model"] == "not-installed":
                self.send({"error": "model 'not-installed' not found"}, status=404)
                return
            pieces = ["<think>Private ", "reasoning</think>\n", "# The Lantern\n", "A story."]
            if self.path == "/api/chat":
                self.stream(
                    [json.dumps({"message": {"content": piece}, "done": False}) + "\n" for piece in pieces]
                    + [json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"]
                )
                return
            if body.get("stream"):
                deltas = [{"delta": {"content": piece}, "finish_reason": None} for piece in pieces]
                deltas.append({"delta": {}, "finish_reason": "length" if body["model"] == "too-long" else "stop"})
                self.stream(
                    [f"data: {json.dumps({'id': 'local', 'choices': [{'index': 0, **delta}]})}\n\n" for delta in deltas]
                    + ["data: [DONE]\n\n"]
                )
                return
            self.send(
                {
                    "id": "local",
                    "object": "chat.completion",
                    "created": 0,
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "<think>Private reasoning</think>\n# The Lantern\nA story.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                }
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1", requests
    server.shutdown()
    server.server_close()
    thread.join()


STORY = [{"role": "user", "content": "Tell a story"}]
SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
@pytest.mark.parametrize("live", [False, True])
def test_local_replies_leave_out_the_reasoning(model_server, server, live):
    url, requests = model_server
    seen = []
    result = server(base_url=url).generate(STORY, on_text=seen.append if live else None)
    assert result.model == "installed-model"
    assert result.content == "# The Lantern\nA story."
    assert result.estimated_cost == 0
    assert requests[0] == ("/v1/models", None)
    assert requests[1][1]["messages"] == STORY
    if live:
        assert seen[0] == "" and seen[-1] == result.content
        assert "reasoning" not in "".join(seen)


def test_openai_compatible_request(model_server):
    url, requests = model_server
    LocalProvider(base_url=url).generate(STORY, 0.7, "story-model", schema=SCHEMA)
    path, body = requests[0]
    assert path == "/v1/chat/completions"
    assert (body["temperature"], body["reasoning_effort"]) == (0.7, "none")
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


def test_ollama_request_sets_the_context_size(model_server):
    url, requests = model_server
    OllamaProvider(base_url=url).generate(STORY, 0.7, "story-model", schema=SCHEMA)
    path, body = requests[0]
    assert path == "/api/chat"
    assert body["options"] == {"temperature": 0.7, "num_ctx": 8192}
    assert (body["format"], body["think"]) == (SCHEMA, False)


def test_schema_is_dropped_when_the_model_cannot_enforce_it(model_server):
    url, requests = model_server
    result = LocalProvider(base_url=url).generate(STORY, model="no-schema", schema=SCHEMA)
    assert result.content == "# The Lantern\nA story."
    assert ["response_format" in body for _, body in requests] == [True, False]


def test_reply_cut_off_by_the_output_limit_is_an_error(model_server):
    url, _ = model_server
    with pytest.raises(LivingStoryworldError, match="output limit"):
        LocalProvider(base_url=url).generate(STORY, model="too-long", on_text=lambda text: None)


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_a_request_can_be_stopped_while_it_streams(model_server, server):
    url, _ = model_server

    def stop(text):
        if text:
            raise GenerationStopped

    with pytest.raises(GenerationStopped):
        server(base_url=url).generate(STORY, model="story-model", on_text=stop)


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_local_errors_name_the_server_and_the_reason(model_server, server):
    with pytest.raises(LivingStoryworldError, match="is not answering at http://127.0.0.1:9/v1"):
        server(base_url="http://127.0.0.1:9/v1").generate(STORY, model="story-model")


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_a_missing_model_is_reported_in_the_servers_words(model_server, server):
    url, _ = model_server
    with pytest.raises(LivingStoryworldError, match="reported an error: .*'not-installed' not found"):
        server(base_url=url).generate(STORY, model="not-installed", on_text=lambda text: None)


@pytest.mark.parametrize("model_server", ["local-test-token"], indirect=True)
def test_local_server_refusal_is_passed_on(model_server):
    url, _ = model_server
    with pytest.raises(LivingStoryworldError, match="reported an error: Unauthorized"):
        LocalProvider(base_url=url).generate(STORY, model="story-model")


@pytest.mark.parametrize("model_server", ["local-test-token"], indirect=True)
@pytest.mark.parametrize("source", ["environment", "settings", "environment_override"])
def test_local_discovery_and_generation_use_the_same_credentials(
    model_server, source, monkeypatch
):
    url, _ = model_server
    monkeypatch.delenv("LOCAL_API_KEY", raising=False)
    settings = UserSettings(text_provider="local", local_base_url=url)
    if source == "settings":
        settings.local_api_key = "local-test-token"
    else:
        monkeypatch.setenv("LOCAL_API_KEY", "local-test-token")
        if source == "environment_override":
            settings.local_api_key = "outdated-token"
    monkeypatch.setattr(
        "living_storyworld.settings.load_user_settings", lambda: settings
    )
    monkeypatch.setattr(
        "living_storyworld.api.settings.load_user_settings", lambda: settings
    )

    client = TestClient(app)
    response = client.post(
        "/api/settings/local-models", json={"provider": "local", "base_url": url}
    )
    assert response.status_code == 200
    assert response.json() == {"models": ["installed-model", "remote:cloud"]}
    result = LocalProvider(
        api_key=get_api_key_for_provider("local", settings)
    ).generate([{"role": "user", "content": "Tell a story"}], model="installed-model")
    assert result.content == "# The Lantern\nA story."
    public_settings = client.get("/api/settings")
    assert public_settings.json()["has_local_key"] is True
    assert "local-test-token" not in public_settings.text
    assert "outdated-token" not in public_settings.text


def test_local_selection_cannot_fall_back_to_a_paid_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    for provider in ("local", "ollama"):
        assert get_available_text_providers(UserSettings(text_provider=provider)) == [
            provider
        ]


def test_free_hosted_selection_cannot_fall_back_to_paid_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "paid-test-key")
    settings = UserSettings(
        text_provider="openrouter",
        openrouter_api_key="free-route-key",
        default_text_model="openrouter/free",
    )
    assert get_available_text_providers(settings) == ["openrouter"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/v1",
        "http://169.254.169.254/v1",
        "file:///etc/passwd",
        "http://user:secret@localhost/v1",
        "http://localhost/v1?key=secret",
    ],
)
def test_local_connection_rejects_nonlocal_or_embedded_credentials(url):
    with pytest.raises(ValueError):
        validate_local_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:1234",
        "http://192.168.1.50:11434",
        "http://100.101.102.103:8000",
        "http://gpu-box:1234",
        "http://gpu-box.local:1234",
        "http://desktop.tail1234.ts.net:8080",
        "http://host.docker.internal:11434",
        "http://[::1]:8080",
    ],
)
def test_local_connection_accepts_servers_on_the_home_network(url):
    assert validate_local_url(url) == f"{url}/v1"


def test_long_local_model_ids_are_saved(tmp_path, monkeypatch):
    from living_storyworld.settings import load_user_settings

    monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")
    model = "/home/someone/models/" + "nested/" * 20 + "Story-Model-Q5_K_M-00001-of-00003.gguf"
    assert TestClient(app).put("/api/settings", json={"default_text_model": model}).status_code == 200
    assert load_user_settings().default_text_model == model


def test_context_size_is_saved_within_limits(tmp_path, monkeypatch):
    monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")
    client = TestClient(app)
    assert client.put("/api/settings", json={"local_context_tokens": 100}).status_code == 422
    assert client.put("/api/settings", json={"local_context_tokens": 16384}).status_code == 200
    assert client.get("/api/settings").json()["local_context_tokens"] == 16384


def test_ollama_does_not_generate_with_a_cloud_model():
    with pytest.raises(ValueError, match="installed local model"):
        OllamaProvider().generate([], model="remote:cloud")


def test_settings_catalog_and_local_discovery_do_not_return_secrets(model_server):
    url, _ = model_server
    client = TestClient(app)
    catalog = client.get("/api/settings/providers").json()
    assert "ollama" in catalog["text"] and "local" in catalog["text"]
    assert "none" in catalog["image"]
    response = client.post(
        "/api/settings/local-models", json={"provider": "ollama", "base_url": url}
    )
    assert response.json() == {"models": ["installed-model"]}


def test_existing_provider_and_model_settings_survive_new_defaults(
    tmp_path, monkeypatch
):
    from living_storyworld.settings import load_user_settings

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "text_provider": "openai",
                "default_text_model": "custom-model",
                "image_provider": "pollinations",
                "default_image_model": "flux",
            }
        )
    )
    monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config)
    settings = load_user_settings()
    assert (settings.text_provider, settings.default_text_model) == (
        "openai",
        "custom-model",
    )
    assert (settings.image_provider, settings.default_image_model) == (
        "pollinations",
        "flux",
    )


def test_pollinations_auth_is_only_in_the_header(tmp_path):
    import io

    from PIL import Image

    from living_storyworld.providers.image import PollinationsProvider

    data = io.BytesIO()
    Image.new("RGB", (4, 4)).save(data, format="PNG")
    response = SimpleNamespace(
        headers={"Content-Type": "image/png"},
        raise_for_status=lambda: None,
        iter_content=lambda chunk_size: [data.getvalue()],
    )
    with patch("requests.get", return_value=response) as get:
        result = PollinationsProvider(api_key="private-key").generate(
            "A sunset / sea", tmp_path / "scene.png", model="flux"
        )
    args = get.call_args
    assert args.args[0].startswith("https://gen.pollinations.ai/image/")
    assert "private-key" not in args.args[0]
    assert args.kwargs["headers"] == {"Authorization": "Bearer private-key"}
    assert result.model == "black-forest-labs/flux.1-schnell"
