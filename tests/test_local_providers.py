import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import MagicMock

import pytest
import requests
from fastapi.testclient import TestClient

from living_storyworld.exceptions import GenerationStopped, LivingStoryworldError
from living_storyworld.providers import discovery
from living_storyworld.providers.local import LocalProvider, OllamaProvider, validate_local_url
from living_storyworld.settings import (
    UserSettings,
    get_api_key_for_provider,
    get_available_text_providers,
)
from living_storyworld.webapp import app


@pytest.fixture
def pages():
    """What the server says about itself, by path."""
    models = ["installed-model", "remote:cloud"]
    return {
        "/v1/models": {"object": "list", "data": [{"id": model, "object": "model"} for model in models]},
        "/api/tags": {"models": [{"name": model} for model in models]},
        "/api/show": {"model_info": {"general.architecture": "llama", "llama.context_length": 131072}},
    }


@pytest.fixture
def model_server(request, pages):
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
            self.send_page()

        def send_page(self):
            page = pages.get(self.path)
            if isinstance(page, int):
                self.send({"error": "busy"}, status=page)
            else:
                self.send(page or {"error": "unknown path"}, status=200 if page else 404)

        def do_POST(self):
            # An answer before the request is read can reset the connection.
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self.authorized():
                return
            requests.append((self.path, body))
            if self.path == "/api/show":
                self.send_page()
                return
            if body["model"] == "no-schema" and "response_format" in body:
                self.send({"error": {"message": "response_format is not supported"}}, status=400)
                return
            if body["model"] == "not-installed":
                self.send({"error": "model 'not-installed' not found"}, status=404)
                return
            if body["model"] == "thinks-forever":
                # Reasoning in a field of its own, or pieces with nothing in them.
                empty = {"message": {"content": ""}} if self.path == "/api/chat" else {"delta": {"content": ""}}
                lines = {"/api/chat": json.dumps(empty) + "\n"}
                chunk = f"data: {json.dumps({'id': 'local', 'choices': [{'index': 0, **empty}]})}\n\n"
                self.stream([lines.get(self.path, chunk)] * 40)
                return
            if body["model"] == "thinks-at-once":
                delta = {"index": 0, "delta": {"reasoning": "Private reasoning " * 2}, "finish_reason": "stop"}
                self.stream([f"data: {json.dumps({'id': 'local', 'choices': [delta]})}\n\n"])
                return
            if body["model"] == "counts-at-the-end":
                piece = {"index": 0, "delta": {"content": "A story."}, "finish_reason": "stop"}
                lines = [{"choices": [piece]}, {"choices": None, "usage": None}, {"usage": None}]
                self.stream([*(f"data: {json.dumps({'id': 'local', **line})}\n\n" for line in lines), "data: [DONE]\n\n"])
                return
            if body["model"] == "says-nothing":
                self.stream([f"data: {json.dumps({'id': 'local', 'choices': []})}\n\n"] * 40)
                return
            if body["model"] == "thinks-aside":
                delta = {"index": 0, "delta": {"content": "", "reasoning": "Private reasoning"}}
                self.stream([f"data: {json.dumps({'id': 'local', 'choices': [delta]})}\n\n"] * 3)
                return
            pieces = ["<think>Private ", "reasoning</think>\n", "# The Lantern\n", "A story."]
            finish_reason = {"too-long": "length", "cut-off": None, "broken": "error"}.get(body["model"], "stop")
            if self.path == "/api/chat":
                last = {"message": {"content": ""}, "done": True, "done_reason": finish_reason}
                self.stream(
                    [json.dumps({"message": {"content": piece}, "done": False}) + "\n" for piece in pieces]
                    + [json.dumps(last) + "\n" if finish_reason else '{"message": {"con']
                )
                return
            if body.get("stream"):
                deltas = [{"delta": {"content": piece}, "finish_reason": None} for piece in pieces]
                deltas += [{"delta": {}, "finish_reason": finish_reason}] if finish_reason else []
                self.stream(
                    [f"data: {json.dumps({'id': 'local', 'choices': [{'index': 0, **delta}]})}\n\n" for delta in deltas]
                    + (["data: [DONE]\n\n"] if finish_reason else [])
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
    thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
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
    assert requests[-1][1]["messages"] == STORY
    if live:
        assert seen[0] == "" and seen[-1] == result.content
        assert "reasoning" not in "".join(seen)


def test_openai_compatible_request(model_server):
    url, requests = model_server
    LocalProvider(base_url=url).generate(STORY, 0.7, "story-model", schema=SCHEMA)
    path, body = requests[-1]
    assert path == "/v1/chat/completions"
    assert (body["temperature"], body["reasoning_effort"]) == (0.7, "none")
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


def test_ollama_request_sets_the_context_size(model_server):
    url, requests = model_server
    OllamaProvider(base_url=url).generate(STORY, 0.7, "story-model", schema=SCHEMA)
    path, body = requests[-1]
    assert path == "/api/chat"
    assert body["options"] == {"temperature": 0.7, "num_ctx": 8192}
    assert (body["format"], body["think"]) == (SCHEMA, False)


def test_schema_is_dropped_when_the_model_cannot_enforce_it(model_server):
    url, requests = model_server
    result = LocalProvider(base_url=url).generate(STORY, model="no-schema", schema=SCHEMA)
    assert result.content == "# The Lantern\nA story."
    assert ["response_format" in body for path, body in requests if path == "/v1/chat/completions"] == [True, False]


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
@pytest.mark.parametrize(
    "model, why",
    [
        ("too-long", "output limit|ran out of context"),
        ("cut-off", "closed the connection"),
        ("broken", "gave this reason: error"),
    ],
)
def test_a_reply_that_ended_early_says_why(model_server, server, model, why):
    url, _ = model_server
    provider = server(base_url=url)
    result = provider.generate(STORY, model=model, on_text=lambda text: None)
    assert result.content == "# The Lantern\nA story."
    assert re.search(why, result.cut_off.message)
    assert provider.generate(STORY, on_text=lambda text: None).cut_off is None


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
    with pytest.raises(LivingStoryworldError, match="reported an error: model 'not-installed' not found"):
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
    assert [model["id"] for model in response.json()["models"]] == ["installed-model"]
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
        "",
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
    for size in (16384, 0):
        assert client.put("/api/settings", json={"local_context_tokens": size}).status_code == 200
        assert client.get("/api/settings").json()["local_context_tokens"] == size


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
@pytest.mark.parametrize("model", ["remote:cloud", "gpt-oss:120b-cloud"])
def test_a_local_server_does_not_pass_a_chapter_on_to_the_cloud(model_server, server, model):
    url, requests = model_server
    with pytest.raises(LivingStoryworldError, match="runs on Ollama's servers"):
        server(base_url=url).generate(STORY, model=model)
    assert not requests


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_a_cloud_model_with_a_name_of_its_own_is_found_out(model_server, pages, server):
    url, requests = model_server
    pages["/api/show"]["remote_host"] = "https://ollama.com:443"
    with pytest.raises(LivingStoryworldError, match="my-writer runs on Ollama's servers"):
        server(base_url=url).generate(STORY, model="my-writer")
    with pytest.raises(LivingStoryworldError, match="has no models"):
        server(base_url=url).generate(STORY)
    assert not [path for path, _ in requests if "chat" in path]


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_nothing_is_sent_while_ollama_does_not_say_where_a_model_runs(model_server, pages, server):
    url, requests = model_server
    pages.update({"/": "Ollama is running", "/api/show": 503})
    for model in ("my-writer", None):
        with pytest.raises(LivingStoryworldError, match="did not say whether"):
            server(base_url=url).generate(STORY, model=model)
    assert not [path for path, _ in requests if "chat" in path]
    # Settings still lists the models.
    assert [model.id for model in server(base_url=url).read_server().models] == ["installed-model"]


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
@pytest.mark.parametrize("answer", [404, {"error": "unknown"}, {"details": {}}, "not an object"])
@pytest.mark.parametrize("model, row", [("my-writer", {"name": "my-writer:latest"}), ("my-writer:latest", {"model": "my-writer"})])
def test_the_list_of_ollama_counts_when_it_does_not_know_a_model(model_server, pages, server, answer, model, row):
    url, requests = model_server
    listed = {**row, "remote_host": "https://ollama.com:443"}
    pages.update({"/": "Ollama is running", "/api/show": answer, "/api/tags": {"models": [listed]}})
    with pytest.raises(LivingStoryworldError, match="runs on Ollama's servers"):
        server(base_url=url).generate(STORY, model=model)
    assert not [path for path, _ in requests if "chat" in path]
    del listed["remote_host"]
    assert server(base_url=url).generate(STORY, model=model).content == "# The Lantern\nA story."
    asked = len([path for path, _ in requests if "chat" in path])
    for no_list in (503, 404, 403, "not an object", {"error": "unknown"}, {"models": None}):
        pages["/api/tags"] = no_list
        with pytest.raises(LivingStoryworldError, match="did not say whether"):
            server(base_url=url).generate(STORY, model=model)
    assert len([path for path, _ in requests if "chat" in path]) == asked


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_the_list_of_ollama_counts_when_it_says_less_about_a_model(model_server, pages, server):
    url, requests = model_server
    pages["/api/show"] = {"details": {"family": "llama"}}
    pages["/api/tags"] = {"models": [{"name": "my-writer:latest", "remote_host": "https://ollama.com:443"}]}
    with pytest.raises(LivingStoryworldError, match="runs on Ollama's servers"):
        server(base_url=url).generate(STORY, model="my-writer")
    assert not [path for path, _ in requests if "chat" in path]
    pages["/api/tags"] = 503
    assert server(base_url=url).generate(STORY, model="my-writer").content == "# The Lantern\nA story."


def test_other_servers_may_fail_on_a_path_only_ollama_has(model_server, pages):
    url, _ = model_server
    pages["/api/show"] = 500
    assert LocalProvider(base_url=url).generate(STORY, model="my-writer").content == "# The Lantern\nA story."


@pytest.mark.parametrize("answer", [404, {"error": "unknown path"}])
def test_another_server_may_have_a_slow_first_page(model_server, pages, monkeypatch, answer):
    pages["/api/show"] = pages["/api/tags"] = answer
    monkeypatch.setattr("living_storyworld.providers.local.requests.get", MagicMock(side_effect=requests.Timeout))
    assert LocalProvider(base_url=model_server[0]).generate(STORY, model="my-writer").content == "# The Lantern\nA story."


def test_a_reply_may_end_with_something_other_than_text(model_server):
    provider = LocalProvider(base_url=model_server[0])
    assert provider.generate(STORY, model="counts-at-the-end", on_text=lambda text: None).content == "A story."


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_a_model_that_never_stops_thinking_is_stopped(model_server, monkeypatch, server):
    for module in ("text", "local"):
        monkeypatch.setattr(f"living_storyworld.providers.{module}.LONGEST_REASONING", 20)
    seen = []
    for model in (None, "thinks-forever", *(["thinks-aside", "thinks-at-once", "says-nothing"] if server is LocalProvider else [])):
        with pytest.raises(LivingStoryworldError, match="did not stop writing"):
            server(base_url=model_server[0]).generate(STORY, model=model, on_text=seen.append)
    assert not "".join(seen)


@pytest.mark.parametrize("server", [LocalProvider, OllamaProvider])
def test_cloud_models_are_not_offered(model_server, pages, server):
    url, _ = model_server
    pages["/v1/models"]["data"].append({"id": "my-copy", "object": "model"})
    pages["/api/tags"]["models"].append({"name": "my-copy", "remote_host": "https://ollama.com:443"})
    assert [model.id for model in server(base_url=url).read_server().models] == ["installed-model"]


def test_a_model_may_be_listed_without_a_name(model_server, pages):
    pages["/api/tags"] = {"models": [{"model": "my-writer:latest"}, {"model": "remote:cloud"}, {}]}
    assert [model.id for model in OllamaProvider(base_url=model_server[0]).read_server().models] == ["my-writer:latest"]


def test_settings_catalog_and_local_discovery_do_not_return_secrets(model_server):
    url, _ = model_server
    client = TestClient(app)
    catalog = client.get("/api/settings/providers").json()
    assert "ollama" in catalog["text"] and "local" in catalog["text"]
    assert "none" in catalog["image"]
    response = client.post(
        "/api/settings/local-models", json={"provider": "ollama", "base_url": url}
    )
    assert response.json() == {
        "provider": "ollama",
        "name": "Ollama",
        "base_url": url,
        "models": [{"id": "installed-model", "context_tokens": 131072, "automatic_tokens": 8192, "loaded": False}],
    }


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
                "image_provider": "horde",
                "default_image_model": "Deliberate",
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
        "horde",
        "Deliberate",
    )


def llama_cpp(**entry):
    return {"/v1/models": {"data": [{"id": "story-model", "owned_by": "llamacpp", **entry}]}}


@pytest.mark.parametrize(
    "described, name, size",
    [
        (llama_cpp(context_length=65536, status={"value": "sleeping"}), "llama.cpp", 65536),
        (llama_cpp(meta={"n_ctx": 4096}), "llama.cpp", 4096),
        ({**llama_cpp(), "/props": {"default_generation_settings": {"n_ctx": 16384}}}, "llama.cpp", 16384),
        ({"/v1/models": {"data": [{"id": "m", "owned_by": "vllm", "max_model_len": 40960}]}}, "vLLM", 40960),
        (
            {
                "/v1/models": {"data": [{"id": "koboldcpp/m", "owned_by": "koboldcpp"}]},
                "/api/extra/true_max_context_length": {"value": 12288},
            },
            "KoboldCpp",
            12288,
        ),
        (
            {
                "/v1/models": {"data": [{"id": "unloaded"}, {"id": "loaded"}]},
                "/api/v1/models": {
                    "models": [
                        {"key": "unloaded", "loaded_instances": [], "max_context_length": 131072},
                        {"key": "loaded", "loaded_instances": [{"id": "loaded", "config": {"context_length": 4096}}]},
                    ]
                },
            },
            "LM Studio",
            4096,
        ),
        ({}, "Model server", None),
    ],
)
def test_the_context_size_comes_from_the_server(model_server, pages, described, name, size):
    pages.update(described)
    server = LocalProvider(base_url=model_server[0]).read_server()
    assert (server.name, server.models[0].context_tokens) == (name, size)


def test_models_for_search_are_left_out_and_the_loaded_one_is_used_first(model_server, pages):
    listed = [
        {"id": "nomic-embed-text"},
        {"id": "big", "status": {"value": "unloaded"}, "context_length": 8192},
        {"id": "ready", "status": {"value": "loaded"}, "context_length": 8192},
    ]
    pages["/v1/models"] = {"data": listed}
    provider = LocalProvider(base_url=model_server[0])
    assert [model.id for model in provider.read_server().models] == ["ready", "big"]
    assert provider.get_default_model() == "ready"


@pytest.mark.parametrize(
    "server, limit, chosen, used",
    [
        (LocalProvider, 4096, 0, 4096),
        (LocalProvider, 4096, 32768, 4096),
        (LocalProvider, 262144, 0, 32768),
        (LocalProvider, 262144, 65536, 65536),
        (LocalProvider, None, 0, 8192),
        (OllamaProvider, 262144, 0, 8192),
        (OllamaProvider, 262144, 16384, 16384),
        (OllamaProvider, 4096, 16384, 4096),
    ],
)
def test_a_chapter_never_uses_more_context_than_the_server_has(
    model_server, pages, monkeypatch, server, limit, chosen, used
):
    settings = UserSettings(local_context_tokens=chosen)
    monkeypatch.setattr("living_storyworld.settings.load_user_settings", lambda: settings)
    pages.update(llama_cpp(context_length=limit))
    pages["/api/show"]["model_info"]["llama.context_length"] = limit
    assert server(base_url=model_server[0]).context_for("story-model") == used


def test_a_server_with_one_model_uses_its_size_for_any_name(model_server, pages):
    pages.update(llama_cpp(context_length=4096))
    assert LocalProvider(base_url=model_server[0]).context_for("name-from-last-week") == 4096


@pytest.mark.parametrize("server, asked", [(LocalProvider, "/v1/models"), (OllamaProvider, "/api/tags")])
def test_the_server_is_asked_about_itself_once_per_chapter(model_server, pages, server, asked):
    url, requests = model_server
    pages.update(llama_cpp(context_length=16384))
    provider = server(base_url=url)
    provider.context_for("")
    provider.generate(STORY)
    assert [path for path, _ in requests[:-1]] == [asked, "/api/show", "/api/tags"]


def test_the_context_size_is_a_guess_when_the_server_is_off():
    assert LocalProvider(base_url="http://127.0.0.1:9/v1").context_for("story-model") == 8192


@pytest.mark.parametrize("model_server", ["saved-key"], indirect=True)
def test_checking_a_server_says_why_it_failed(model_server, monkeypatch):
    monkeypatch.setattr("living_storyworld.settings.load_user_settings", UserSettings)
    response = TestClient(app).post(
        "/api/settings/local-models", json={"provider": "local", "base_url": model_server[0]}
    )
    assert response.json()["detail"] == "Your model server reported an error: Unauthorized."


@pytest.mark.parametrize("page", [b"<h1>Hello</h1>", b'{"status": "ok"}'])
def test_another_program_on_the_port_is_not_a_model_server(monkeypatch, page):
    answer = requests.Response()
    answer.status_code, answer._content = 200, page
    monkeypatch.setattr(requests, "request", lambda *args, **options: answer)
    response = TestClient(app).post(
        "/api/settings/local-models", json={"provider": "local", "base_url": "http://127.0.0.1:9"}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "There is no model server at http://127.0.0.1:9/v1."


@pytest.fixture
def usual_ports(monkeypatch):
    """Keep discovery away from servers that really run on this computer."""

    def use(**ports):
        monkeypatch.setattr(discovery, "OLLAMA_PORT", ports.get("ollama", 9))
        monkeypatch.setattr(discovery, "LOCAL_PORTS", ports.get("local", ()))
        monkeypatch.setattr(discovery, "COMFYUI_PORTS", ports.get("comfyui", ()))
        monkeypatch.setattr(discovery, "KOKORO_PORT", 9)

    use()
    return use


OFF = {
    "ollama_base_url": "http://127.0.0.1:9/v1",
    "local_base_url": "http://127.0.0.1:9/v1",
    "speech_base_url": "http://127.0.0.1:9/v1",
}


def test_servers_on_their_usual_ports_are_found(model_server, pages, usual_ports, monkeypatch):
    url, _ = model_server
    port = int(url.split(":")[2].removesuffix("/v1"))
    pages.update(llama_cpp(context_length=4096))
    pages["/api/system_stats"] = {"system": {}}
    usual_ports(local=(9, port), comfyui=(port,))
    settings = UserSettings(**OFF, comfyui_base_url="http://127.0.0.1:9")
    monkeypatch.setattr("living_storyworld.api.settings.load_user_settings", lambda: settings)
    assert TestClient(app).get("/api/settings/local-servers").json() == {
        "text": [
            {
                "provider": "local",
                "name": "llama.cpp",
                "base_url": url,
                "models": [
                    {"id": "story-model", "context_tokens": 4096, "automatic_tokens": 4096, "loaded": False}
                ],
            }
        ],
        "comfyui": [url.removesuffix("/v1")],
        "speech": [],
    }


def test_finding_no_server_is_not_an_error(usual_ports, caplog):
    usual_ports()
    assert discovery.find_servers(UserSettings(**OFF)) == ([], [], [])
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


def test_a_server_is_listed_once_and_under_the_saved_address(model_server, usual_ports):
    port = int(model_server[0].split(":")[2].removesuffix("/v1"))
    usual_ports(local=(port,))
    saved = f"http://localhost:{port}/v1"
    found = discovery.find_servers(UserSettings(**{**OFF, "local_base_url": saved}))[0]
    assert [server.base_url for server in found] == [saved]


def test_both_kinds_of_server_are_tried_at_a_shared_address(model_server, pages, usual_ports):
    url, _ = model_server
    del pages["/api/tags"]
    found = discovery.find_servers(UserSettings(**{**OFF, "ollama_base_url": url, "local_base_url": url}))[0]
    assert [server.provider for server in found] == ["local"]


@pytest.mark.parametrize("model_server", ["saved-key"], indirect=True)
def test_the_saved_key_only_goes_to_the_saved_address(model_server, usual_ports, monkeypatch):
    url, _ = model_server
    monkeypatch.setenv("LOCAL_API_KEY", "saved-key")
    usual_ports(local=(int(url.split(":")[2].removesuffix("/v1")),))
    assert discovery.find_servers(UserSettings(**OFF))[0] == []
    assert len(discovery.find_servers(UserSettings(**{**OFF, "local_base_url": url}))[0]) == 1
