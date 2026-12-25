"""Ollama and OpenAI-compatible servers on this computer or the home network."""

import json
from ipaddress import ip_address, ip_network
from urllib.parse import urlparse

from ..exceptions import GenerationStopped, LivingStoryworldError, error_details
from .text import OpenAICompatibleProvider, without_reasoning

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


class LocalProvider(OpenAICompatibleProvider):
    """An OpenAI-compatible server such as LM Studio, llama.cpp, vLLM or KoboldCpp."""

    provider_id = "local"
    provider_name = "Your model server"
    requires_api_key = False
    # Loading a large model or reading a long prompt can take minutes before the first word.
    timeout = 600
    max_retries = 0

    def __init__(self, api_key=None, *, base_url=None):
        from ..settings import get_api_key_for_provider, load_user_settings

        settings = load_user_settings()
        self.base_url = validate_local_url(base_url or getattr(settings, f"{self.provider_id}_base_url"))
        self.api_key = api_key or get_api_key_for_provider(self.provider_id, settings) or "local"
        self.reasoning_effort = settings.local_reasoning_effort

    def request_options(self, model, temperature):
        options = {"temperature": temperature}
        if self.reasoning_effort != "default":
            options["reasoning_effort"] = self.reasoning_effort
        return options

    def list_models(self) -> list[str]:
        from openai import OpenAI

        with OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=8, max_retries=0) as client:
            return [item.id for item in client.models.list()]

    def get_default_model(self) -> str:
        try:
            models = self.list_models()
        except Exception as exc:
            raise self.explain(exc) from exc
        if not models:
            raise LivingStoryworldError(
                f"{self.provider_name} has no models. Load one, then check the connection in Settings."
            )
        return models[0]

    def explain(self, error):
        import httpx
        import openai
        import requests

        if isinstance(error, LivingStoryworldError):
            return error
        # Checked first: openai counts a timeout as a connection error.
        if isinstance(error, (openai.APITimeoutError, httpx.ReadTimeout, requests.ReadTimeout)):
            return LivingStoryworldError(
                f"{self.provider_name} took too long to answer",
                help_text="Try a smaller model or a shorter chapter",
            )
        if isinstance(error, (openai.APIConnectionError, httpx.TransportError, requests.ConnectionError)):
            return LivingStoryworldError(
                f"{self.provider_name} is not answering at {self.base_url}",
                help_text="Start it, then check the connection in Settings",
            )
        return LivingStoryworldError(
            f"{self.provider_name} reported an error: {error_details(error) or type(error).__name__}",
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

    def __init__(self, api_key=None, *, base_url=None):
        from ..settings import load_user_settings

        super().__init__(api_key, base_url=base_url)
        self.context_tokens = load_user_settings().local_context_tokens

    def list_models(self):
        return [name for name in super().list_models() if not name.endswith(("-cloud", ":cloud"))]

    def generate(self, messages, temperature=1.0, model=None, *, schema=None, on_text=None):
        import requests

        model_name = model or self.get_default_model()
        if model_name.endswith(("-cloud", ":cloud")):
            raise ValueError(
                "Choose an installed local model for Ollama. Cloud models are not part of the free local connection."
            )
        request = {
            "model": model_name,
            "messages": messages,
            "options": {"temperature": temperature, "num_ctx": self.context_tokens},
        }
        if schema:
            request["format"] = schema
        if self.reasoning_effort != "default":
            request["think"] = False if self.reasoning_effort == "none" else self.reasoning_effort
        reply, finish_reason = "", None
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
                    update = json.loads(line)
                    if update.get("error"):
                        raise LivingStoryworldError(f"Ollama reported an error: {update['error']}")
                    reply += update.get("message", {}).get("content", "")
                    finish_reason = update.get("done_reason") or finish_reason
                    if on_text:
                        on_text(without_reasoning(reply))
        except GenerationStopped:
            raise
        except Exception as exc:
            raise self.explain(exc) from exc
        if finish_reason == "length":
            raise LivingStoryworldError(
                "Ollama ran out of context before finishing",
                help_text="Raise the context size in Settings or choose a shorter chapter",
            )
        return self._result(reply, model_name, messages)
