"""Text generation providers."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..exceptions import GenerationStopped, InvalidModelError, LivingStoryworldError, handle_api_error
from .catalog import TEXT_PROVIDERS, default_model, text_cost

Messages = list[dict[str, str]]


def _init_api_key(
    env_var: str, provider_name: str, api_key: Optional[str] = None
) -> str:
    """Get API key from parameter or environment variable."""
    key = api_key or os.environ.get(env_var)
    if not key:
        raise RuntimeError(f"{provider_name} API key not found. Add it in Settings or set {env_var}.")
    return key


def without_reasoning(text: str) -> str:
    """Drop the reasoning some servers send as part of the reply.

    Works on a reply that is still arriving: nothing is returned until the reasoning ends.
    """
    if "</think>" in text:
        return text.split("</think>", 1)[1].lstrip()
    start = text.lstrip()
    return "" if start.startswith("<think>") or "<think>".startswith(start) else text


@dataclass
class TextGenerationResult:
    """Result from text generation."""

    content: str
    provider: str
    model: str
    estimated_cost: Optional[float]  # USD; None when pricing is not known


class TextProvider(ABC):
    """A service that writes text. provider_id is its key in the catalog."""

    provider_id: str
    provider_name: str
    requires_api_key = True

    @abstractmethod
    def generate(
        self,
        messages: Messages,
        temperature: float = 1.0,
        model: Optional[str] = None,
        *,
        schema: Optional[dict] = None,
        on_text: Optional[Callable[[str], None]] = None,
    ) -> TextGenerationResult:
        """Reply to messages.

        schema is a JSON schema for the reply. Providers enforce it when they can, so the
        messages must still describe the JSON and the caller must still check it.
        on_text receives the whole reply so far each time more of it arrives. It can raise
        GenerationStopped to end the request.
        """

    def get_default_model(self) -> str:
        return default_model(self.provider_id)

    def estimate_cost(self, messages: Messages, model: Optional[str] = None) -> Optional[float]:
        """Estimate cost in USD for a reply of about 1,000 tokens."""
        return self._cost(messages, model or self.get_default_model(), "x" * 4000)

    def _cost(self, messages: Messages, model: str, reply: str) -> Optional[float]:
        prompt_length = sum(len(message["content"]) for message in messages)
        return text_cost(self.provider_id, model, max(1, prompt_length // 4), len(reply) // 4)

    def _result(self, reply: str, model: str, messages: Messages, usage: Optional[tuple[int, int]] = None) -> TextGenerationResult:
        content = without_reasoning(reply)
        if not content.strip():
            raise LivingStoryworldError(f"{self.provider_name} returned no text. Try again or choose another model.")
        cost = text_cost(self.provider_id, model, *usage) if usage else self._cost(messages, model, reply)
        return TextGenerationResult(content, self.provider_id, model, cost)


class OpenAICompatibleProvider(TextProvider):
    """Anything that speaks OpenAI's chat completions API."""

    env_var: str
    base_url: Optional[str] = None
    timeout = 120
    max_retries = 1

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = _init_api_key(self.env_var, self.provider_name, api_key)

    def request_options(self, model: str, temperature: float) -> dict[str, Any]:
        return {"temperature": temperature}

    def explain(self, error: Exception) -> LivingStoryworldError:
        return handle_api_error(error, self.provider_name)

    def generate(self, messages, temperature=1.0, model=None, *, schema=None, on_text=None) -> TextGenerationResult:
        from openai import BadRequestError, OpenAI, UnprocessableEntityError

        model_name = model or self.get_default_model()
        request = {"model": model_name, "messages": messages, **self.request_options(model_name, temperature)}
        client = OpenAI(
            api_key=self.api_key, base_url=self.base_url, timeout=self.timeout, max_retries=self.max_retries
        )
        try:
            if schema:
                enforced = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
                try:
                    reply, finish_reason, usage = self._send(client, {**request, "response_format": enforced}, on_text)
                except (BadRequestError, UnprocessableEntityError):
                    # Not every model behind these APIs can enforce a schema.
                    reply, finish_reason, usage = self._send(client, request, on_text)
            else:
                reply, finish_reason, usage = self._send(client, request, on_text)
        except GenerationStopped:
            raise
        except Exception as exc:
            raise self.explain(exc) from exc
        finally:
            client.close()
        if finish_reason == "length":
            raise LivingStoryworldError(
                f"{self.provider_name} reached its output limit before finishing",
                help_text="Choose a shorter chapter, turn reasoning off in Settings or raise the model's output limit",
            )
        return self._result(reply, model_name, messages, usage)

    @staticmethod
    def _send(client, request: dict, on_text) -> tuple[str, Optional[str], Optional[tuple[int, int]]]:
        """Return the reply, why it ended and its (input, output) token counts."""
        if on_text is None:
            response = client.chat.completions.create(**request)
            choice, usage = response.choices[0], response.usage
            tokens = (usage.prompt_tokens, usage.completion_tokens) if usage else None
            return choice.message.content or "", choice.finish_reason, tokens
        reply, finish_reason = "", None
        with client.chat.completions.create(**request, stream=True) as chunks:
            for chunk in chunks:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                finish_reason = choice.finish_reason or finish_reason
                reply += choice.delta.content or ""
                on_text(without_reasoning(reply))
        return reply, finish_reason, None


class OpenAIProvider(OpenAICompatibleProvider):
    provider_id = "openai"
    provider_name = "OpenAI"
    env_var = "OPENAI_API_KEY"

    def request_options(self, model, temperature):
        if not model.startswith(("gpt-", "ft:", "o3", "o4")):
            raise InvalidModelError("OpenAI", model, [item["id"] for item in TEXT_PROVIDERS["openai"]["models"]])
        # The GPT-5 family and the o-series reject sampling parameters.
        # https://developers.openai.com/api/docs/guides/latest-model
        if model.startswith("gpt-5.6"):
            return {"reasoning_effort": "none"}
        if model.startswith(("gpt-5", "gpt-6", "o3", "o4")):
            return {}
        return {"temperature": temperature}


class TogetherAIProvider(OpenAICompatibleProvider):
    provider_id = "together"
    provider_name = "Together AI"
    env_var = "TOGETHER_API_KEY"
    base_url = "https://api.together.xyz/v1"


class HuggingFaceProvider(OpenAICompatibleProvider):
    """Hugging Face Inference Providers router."""

    provider_id = "huggingface"
    provider_name = "Hugging Face"
    env_var = "HUGGINGFACE_API_KEY"
    base_url = "https://router.huggingface.co/v1"


class GroqProvider(OpenAICompatibleProvider):
    provider_id = "groq"
    provider_name = "Groq"
    env_var = "GROQ_API_KEY"
    base_url = "https://api.groq.com/openai/v1"


class OpenRouterProvider(OpenAICompatibleProvider):
    provider_id = "openrouter"
    provider_name = "OpenRouter"
    env_var = "OPENROUTER_API_KEY"
    base_url = "https://openrouter.ai/api/v1"


class GeminiProvider(TextProvider):
    provider_id = "gemini"
    provider_name = "Gemini"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = _init_api_key("GEMINI_API_KEY", "Gemini", api_key)

    def generate(self, messages, temperature=1.0, model=None, *, schema=None, on_text=None) -> TextGenerationResult:
        from google import genai
        from google.genai import types

        model_name = model or self.get_default_model()
        if model_name.startswith(("gemini-1.", "gemini-2.0")):
            raise ValueError("This Gemini model has retired. Choose a current model in Settings or Edit world.")
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents: list = [
            types.Content(
                role="model" if m["role"] == "assistant" else "user",
                parts=[types.Part.from_text(text=m["content"])],
            )
            for m in messages
            if m["role"] != "system"
        ]
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            temperature=temperature,
            response_mime_type="application/json" if schema else None,
            response_json_schema=schema,
        )
        reply, usage = "", None
        with genai.Client(api_key=self.api_key, http_options=types.HttpOptions(timeout=120_000)) as client:
            if on_text is None:
                response = client.models.generate_content(model=model_name, contents=contents, config=config)
                reply, usage = response.text or "", response.usage_metadata
            else:
                for chunk in client.models.generate_content_stream(
                    model=model_name, contents=contents, config=config
                ):
                    reply += chunk.text or ""
                    usage = chunk.usage_metadata or usage
                    on_text(reply)
        if not reply:
            raise ValueError("Gemini returned no story. The request may have been blocked; try a different premise.")
        tokens = None
        if usage and usage.prompt_token_count is not None:
            tokens = (usage.prompt_token_count, (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
        return self._result(reply, model_name, messages, tokens)


HOSTED_PROVIDERS = {
    provider.provider_id: provider
    for provider in (
        OpenAIProvider,
        TogetherAIProvider,
        HuggingFaceProvider,
        GroqProvider,
        OpenRouterProvider,
        GeminiProvider,
    )
}


def get_text_provider(provider_name: str, api_key: Optional[str] = None) -> TextProvider:
    """Create a provider by its catalog key. Without an api_key it reads the environment."""
    from .local import LocalProvider, OllamaProvider

    providers = {"local": LocalProvider, "ollama": OllamaProvider, **HOSTED_PROVIDERS}
    provider_class = providers.get(provider_name.lower())
    if not provider_class:
        raise ValueError(
            f"Unknown text provider: {provider_name}. Available providers: {', '.join(providers)}"
        )
    return provider_class(api_key=api_key)
