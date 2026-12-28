"""Ollama and OpenAI-compatible servers on this computer or the home network."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from ipaddress import ip_address, ip_network
from typing import TYPE_CHECKING, Any, Optional, Union
from urllib.parse import urlparse

import requests

from ..exceptions import GenerationStopped, LivingStoryworldError, error_details
from .text import LONGEST_REASONING, OpenAICompatibleProvider, endless_reply, without_reasoning

if TYPE_CHECKING:
    from ..settings import UserSettings  # Reads the catalog in this package

logger = logging.getLogger(__name__)

# Used when neither Settings nor the server gives a context size.
USUAL_CONTEXT_TOKENS = 8192
# More than this makes the first word of a chapter slow. It can still be chosen in Settings.
LARGEST_AUTOMATIC_CONTEXT = 32_768
OWNERS = {"llamacpp": "llama.cpp", "koboldcpp": "KoboldCpp", "vllm": "vLLM", "tabbyAPI": "TabbyAPI"}

HOME_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa", ".ts.net")
TAILNET = ip_network("100.64.0.0/10")


def is_home_host(host: str) -> bool:
    """Whether a host name or address belongs to this computer or a private network."""
    try:
        address = ip_address(host)
    except ValueError:
        return bool(host) and ("." not in host or host.endswith(HOME_SUFFIXES))
    if address.is_link_local or address.is_unspecified:
        return False
    return address.is_loopback or address.is_private or (address.version == 4 and address in TAILNET)


def validate_local_url(value: str, default_path: str = "/v1") -> str:
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    try:
        home = is_home_host(parsed.hostname or "")
        port = parsed.port
    except ValueError:
        home = False
        port = None
    if (
        not home
        or parsed.scheme not in {"http", "https"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Use a server on this computer or your own network, such as "
            "http://127.0.0.1:1234/v1 or http://192.168.1.20:11434/v1."
        )
    if port == 0:
        raise ValueError("The local server port must be greater than zero.")
    return value if parsed.path.rstrip("/") else f"{value}{default_path}"


@dataclass
class LocalModel:
    id: str
    context_tokens: Optional[int] = None  # The most one request can use. None when the server does not say.
    automatic_tokens: int = USUAL_CONTEXT_TOKENS  # What the app uses when Settings leaves it to the app.
    loaded: bool = False


@dataclass
class LocalServer:
    provider: str
    name: str
    base_url: str
    models: list[LocalModel]  # Loaded ones first.


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _dicts(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _tokens(*values: Any) -> Optional[int]:
    return next((value for value in values if isinstance(value, int) and value > 0), None)


def _named_as_cloud(model_id: str) -> bool:
    return model_id.endswith(("-cloud", ":cloud"))


def _without_tag(model_id: str) -> str:
    """Ollama adds the usual tag to a name that has none."""
    return model_id.removesuffix(":latest")


def _writes_here(model_id: Any) -> bool:
    """Servers list the models they use for search next to the ones that write."""
    return isinstance(model_id, str) and "embed" not in model_id.lower() and not _named_as_cloud(model_id)


def _gave_no_answer(error: requests.RequestException) -> bool:
    """Whether a server may know more than it said. One that does not know a path says so."""
    if isinstance(error, requests.HTTPError):
        return error.response.status_code >= 500
    return not isinstance(error, requests.exceptions.InvalidJSONError)


class LocalProvider(OpenAICompatibleProvider):
    """An OpenAI-compatible server such as LM Studio, llama.cpp, vLLM or KoboldCpp."""

    provider_id = "local"
    provider_name = "Your model server"
    requires_api_key = False
    # Loading a large model or reading a long prompt can take minutes before the first word.
    timeout = 600
    max_retries = 0
    check_timeout: Union[float, tuple[float, float]] = 8
    _contexts: dict[str, int]
    _details: dict[str, dict]
    _remote: dict[str, bool]

    def __init__(self, api_key=None, *, base_url=None, settings: Optional["UserSettings"] = None):
        from ..settings import get_api_key_for_provider, load_user_settings

        settings = settings or load_user_settings()
        if base_url is None:
            base_url = getattr(settings, f"{self.provider_id}_base_url")
        self.base_url = validate_local_url(base_url)
        self.api_key = api_key or get_api_key_for_provider(self.provider_id, settings) or "local"
        self.reasoning_effort = settings.local_reasoning_effort
        self.context_tokens = settings.local_context_tokens
        self._contexts = {}
        self._details = {}
        self._remote = {}

    def request_options(self, model, temperature):
        if self._in_the_cloud(model):
            raise LivingStoryworldError(
                f"{model} runs on Ollama's servers, not on yours", help_text="Choose another model in Settings"
            )
        options = {"temperature": temperature}
        if self.reasoning_effort != "default":
            options["reasoning_effort"] = self.reasoning_effort
        return options

    def _read(self, path: str, **options) -> dict:
        """Ask the server about itself. path is below its root, not below /v1."""
        response = requests.request(
            "POST" if options else "GET",
            f"{self.base_url.removesuffix('/v1')}{path}",
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.check_timeout,
            allow_redirects=False,
            **options,
        )
        response.raise_for_status()
        return _dict(response.json())

    def _ask_ollama(self, model: str) -> dict:
        """What Ollama says about a model. It can also be added as another server. Empty for every other kind."""
        if model not in self._details:
            try:
                self._details[model] = self._read("/api/show", json={"model": model})
            except requests.RequestException as exc:
                logger.debug("%s does not say more about %s: %s", self.base_url, model, exc)
                if _gave_no_answer(exc) and self._may_be_ollama(exc):
                    raise
                self._details[model] = {}
        return self._details[model]

    def _may_be_ollama(self, error: requests.RequestException) -> bool:
        """Whether Ollama can be the server that gave this error instead of saying where a model runs."""
        root = self.base_url.removesuffix("/v1")
        try:
            return "Ollama is running" in requests.get(root, timeout=self.check_timeout, allow_redirects=False).text
        except requests.RequestException:
            # Its first page is slow or broken too. A server that knows no such path is another one.
            return _gave_no_answer(error)

    def _is_listed_as_remote(self, model: str, known: bool) -> bool:
        """known is whether the server has said something about the model. If not, it has to have a list."""
        try:
            return _without_tag(model) in self._read_remote()
        except requests.RequestException as exc:
            if not known and self._may_be_ollama(exc):
                raise
            return False

    def _in_the_cloud(self, model: str) -> bool:
        """Whether Ollama passes the model's requests on to its own servers. A copy can have any name."""
        if _named_as_cloud(model):
            return True
        try:
            if model not in self._remote:
                details = self._ask_ollama(model)
                known = bool(details.get("details") or details.get("model_info"))
                self._remote[model] = bool(details.get("remote_host")) or self._is_listed_as_remote(model, known)
            return self._remote[model]
        except requests.ConnectionError as exc:
            raise self.explain(exc) from exc
        except requests.RequestException as exc:
            raise LivingStoryworldError(
                f"{self.provider_name} did not say whether {model} runs on your computer or on Ollama's servers",
                help_text="Nothing was sent to the model. Try again, or restart the server",
            ) from exc

    def read_server(self) -> LocalServer:
        """The server's name and its models for writing."""
        path = "/v1/models" if self.base_url.endswith("/v1") else "/models"
        listed = self._read(path).get("data")
        if not isinstance(listed, list):
            raise LivingStoryworldError(f"There is no model server at {self.base_url}")
        entries = [entry for entry in _dicts(listed) if _writes_here(entry.get("id"))]
        models = []
        for entry in entries:
            meta, status = _dict(entry.get("meta")), _dict(entry.get("status"))
            models.append(
                LocalModel(
                    entry["id"],
                    _tokens(entry.get("context_length"), meta.get("n_ctx"), entry.get("max_model_len")),
                    loaded=status.get("value") in {"loaded", "sleeping"},
                )
            )
        owner = entries[0].get("owned_by") if entries else None
        name = OWNERS.get(str(owner), "")
        if not any(model.context_tokens for model in models):
            name = self._read_native_api(owner, models) or name
        if not name:
            models = self._without_remote(models)
        return self._server(name or "Model server", models)

    def _without_remote(self, models: list[LocalModel]) -> list[LocalModel]:
        """Only Ollama lists models that run somewhere else."""
        try:
            remote = self._read_remote()
        except requests.RequestException as exc:
            logger.debug("%s does not say where its models run: %s", self.base_url, exc)
            return models
        return [model for model in models if _without_tag(model.id) not in remote]

    def _read_remote(self) -> set[str]:
        """The models that Ollama lists as running on its own servers, without the usual tag."""
        listed = self._read("/api/tags").get("models")
        if not isinstance(listed, list):
            raise requests.exceptions.InvalidJSONError("There is no list of models")
        return {_without_tag(str(entry.get("name") or entry.get("model"))) for entry in _dicts(listed) if entry.get("remote_host")}

    def _server(self, name: str, models: list[LocalModel]) -> LocalServer:
        for model in models:
            model.automatic_tokens = self.automatic_context(model.context_tokens)
        return LocalServer(self.provider_id, name, self.base_url, sorted(models, key=lambda model: not model.loaded))

    def _read_native_api(self, owner: Optional[str], models: list[LocalModel]) -> str:
        """Fill in what these servers only say outside the OpenAI API. Returns the name of LM Studio."""
        try:
            if owner == "koboldcpp":
                size = _tokens(self._read("/api/extra/true_max_context_length").get("value"))
            elif owner == "llamacpp":
                size = _tokens(_dict(self._read("/props").get("default_generation_settings")).get("n_ctx"))
            else:
                running = {
                    instance.get("id"): _dict(instance.get("config")).get("context_length")
                    for entry in _dicts(self._read("/api/v1/models")["models"])
                    for instance in _dicts(entry.get("loaded_instances"))
                }
                for model in models:
                    model.loaded = model.id in running
                    model.context_tokens = _tokens(running.get(model.id))
                return "LM Studio"
        except (requests.RequestException, KeyError) as exc:
            logger.debug("%s does not say more about its models: %s", self.base_url, exc)
            return ""
        for model in models:
            model.context_tokens = size
        return ""

    @cached_property
    def _models(self) -> list[LocalModel]:
        """Read once, because every request to a localhost address can take two seconds on Windows."""
        return self.read_server().models

    def get_default_model(self) -> str:
        try:
            models = self._models
        except Exception as exc:
            raise self.explain(exc) from exc
        here = next((model.id for model in models if not self._in_the_cloud(model.id)), None)
        if here is None:
            raise LivingStoryworldError(
                f"{self.provider_name} has no models. Load one, then check the connection in Settings."
            )
        return here

    def context_limit(self, model: str) -> Optional[int]:
        """The most tokens the server gives a model, if it says."""
        models = self._models
        # A server with one model answers to any name.
        chosen = models if len(models) == 1 else [entry for entry in models if entry.id == model]
        return chosen[0].context_tokens if chosen else None

    def automatic_context(self, limit: Optional[int]) -> int:
        """What to use when Settings leaves the context size to the app."""
        return min(limit, LARGEST_AUTOMATIC_CONTEXT) if limit else USUAL_CONTEXT_TOKENS

    def context_for(self, model: str) -> int:
        try:
            model = model or self.get_default_model()
            if model in self._contexts:
                return self._contexts[model]
            limit = self.context_limit(model)
        except Exception as exc:
            # The request that follows reports a server that is not answering.
            logger.debug("No context size from %s: %s", self.base_url, exc)
            limit = None
        chosen = self.context_tokens or self.automatic_context(limit)
        self._contexts[model] = min(chosen, limit or chosen)
        return self._contexts[model]

    def explain(self, error):
        import httpx2
        import openai

        if isinstance(error, LivingStoryworldError):
            return error
        if isinstance(error, requests.JSONDecodeError):
            return LivingStoryworldError(f"There is no model server at {self.base_url}")
        # Checked first: openai counts a timeout as a connection error.
        if isinstance(error, (openai.APITimeoutError, httpx2.ReadTimeout, requests.ReadTimeout)):
            return LivingStoryworldError(
                f"{self.provider_name} took too long to answer",
                help_text="Try a smaller model or a shorter chapter",
            )
        lost = (requests.ConnectionError, requests.exceptions.ChunkedEncodingError)
        if isinstance(error, (openai.APIConnectionError, httpx2.TransportError, *lost)):
            return LivingStoryworldError(
                f"{self.provider_name} is not answering at {self.base_url}",
                help_text="Start it, then check the connection in Settings",
            )
        status = getattr(getattr(error, "response", None), "status_code", None)
        reason = error_details(error) or (f"error {status}" if status else type(error).__name__)
        return LivingStoryworldError(
            f"{self.provider_name} reported an error: {reason}",
            help_text="Check that the selected model is installed and loaded",
        )

    def estimate_cost(self, messages, model=None):
        return 0.0

    def _cost(self, messages, model, reply):
        return 0.0


class OllamaProvider(LocalProvider):
    """Ollama's own API, because its OpenAI-compatible one cannot set the context size."""

    provider_id = "ollama"
    provider_name = "Ollama"

    def _may_be_ollama(self, error):
        return True

    def read_server(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            for model, limit in zip(self._models, pool.map(self.context_limit, [model.id for model in self._models])):
                model.context_tokens = limit
        return self._server("Ollama", self._models)

    @cached_property
    def _models(self):
        listed = self._read("/api/tags").get("models")
        if not isinstance(listed, list):
            raise LivingStoryworldError(f"Ollama is not at {self.base_url}")
        names = [entry.get("name") or entry.get("model") for entry in _dicts(listed) if not entry.get("remote_host")]
        return [LocalModel(name) for name in names if _writes_here(name)]

    def context_limit(self, model):
        """The size the model was made for. Ollama runs it with whatever size it is asked for."""
        try:
            details = _dict(self._ask_ollama(model).get("model_info"))
        except requests.RequestException:
            return None
        return _tokens(details.get(f"{details.get('general.architecture')}.context_length"))

    def automatic_context(self, limit):
        # Every token takes video memory here, so a larger size has to be chosen.
        return min(limit or USUAL_CONTEXT_TOKENS, USUAL_CONTEXT_TOKENS)

    def generate(self, messages, temperature=1.0, model=None, *, schema=None, on_text=None):
        model_name = model or self.get_default_model()
        options = self.request_options(model_name, temperature)
        reasoning = options.pop("reasoning_effort", None)
        request = {
            "model": model_name,
            "messages": messages,
            "options": {**options, "num_ctx": self.context_for(model_name)},
        }
        if schema:
            request["format"] = schema
        if reasoning:
            request["think"] = False if reasoning == "none" else reasoning
        reply, finish_reason, received = "", None, 0
        try:
            with requests.post(
                f"{self.base_url.removesuffix('/v1')}/api/chat",
                json=request,
                headers={"Authorization": f"Bearer {self.api_key}"},
                stream=True,
                timeout=(8, self.timeout),
            ) as response:
                if not response.ok:
                    _ = response.content  # The reason cannot be read once the stream is closed.
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    try:
                        update = json.loads(line)
                    except ValueError:
                        break  # The connection closed in the middle of a line.
                    if update.get("error"):
                        raise LivingStoryworldError(f"Ollama reported an error: {update['error']}")
                    message = update.get("message", {})
                    reply += message.get("content", "")
                    received += max(1, len(message.get("content", "")) + len(message.get("thinking") or ""))
                    if received > LONGEST_REASONING:
                        raise endless_reply()
                    if update.get("done"):
                        finish_reason = update.get("done_reason") or "stop"
                    if on_text:
                        on_text(without_reasoning(reply))
        except GenerationStopped:
            raise
        except Exception as exc:
            raise self.explain(exc) from exc
        return self._result(reply, finish_reason, model_name, messages)

    def _out_of_room(self):
        return LivingStoryworldError(
            "Ollama ran out of context before finishing",
            help_text="Raise the context size in Settings or choose a shorter chapter",
        )
