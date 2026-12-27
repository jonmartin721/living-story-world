"""Text generation providers."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Callable, Optional

from ..exceptions import (
    ContentPolicyError,
    GenerationStopped,
    InvalidModelError,
    LivingStoryworldError,
    handle_api_error,
)
from .catalog import TEXT_PROVIDERS, default_model, text_cost

if TYPE_CHECKING:
    from ..settings import UserSettings  # Reads the catalog in this package

Messages = list[dict[str, str]]

# Hosted models take far more than this. It bounds the cost of a long story.
HOSTED_CONTEXT_TOKENS = 32_768
# In characters. Some models think longer than they write, and a few never stop.
LONGEST_REASONING = 400_000
# Not every server uses the ones from OpenAI's API. An unknown one is not trusted to be a good ending.
GOOD_ENDINGS = {"stop", "eos", "eos_token", "end_turn", "stop_sequence", "tool_calls", "function_call"}


def _init_api_key(
    env_var: str, provider_name: str, api_key: Optional[str] = None
) -> str:
    """Get API key from parameter or environment variable."""
    key = api_key or os.environ.get(env_var)
    if not key:
        raise RuntimeError(f"{provider_name} API key not found. Add it in Settings or set {env_var}.")
    return key


def endless_reply() -> LivingStoryworldError:
    return LivingStoryworldError("The model did not stop writing", help_text="Try again or choose another model")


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
    cut_off: Optional[LivingStoryworldError] = None  # Why the reply ended early, if it did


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

    def context_for(self, model: str) -> int:
        """How many tokens a prompt and its reply can use together."""
        return HOSTED_CONTEXT_TOKENS

    def estimate_cost(self, messages: Messages, model: Optional[str] = None) -> Optional[float]:
        """Estimate cost in USD for a reply of about 1,000 tokens."""
        return self._cost(messages, model or self.get_default_model(), "x" * 4000)

    def _cost(self, messages: Messages, model: str, reply: str) -> Optional[float]:
        prompt_length = sum(len(message["content"]) for message in messages)
        return text_cost(self.provider_id, model, max(1, prompt_length // 4), len(reply) // 4)

    def _result(
        self,
        reply: str,
        finish_reason: Optional[str],
        model: str,
        messages: Messages,
        usage: Optional[tuple[int, int]] = None,
    ) -> TextGenerationResult:
        content, cut_off = without_reasoning(reply), self._why_cut_off(finish_reason)
        if not content.strip():
            raise cut_off or LivingStoryworldError(
                f"{self.provider_name} returned no text. Try again or choose another model."
            )
        cost = text_cost(self.provider_id, model, *usage) if usage else self._cost(messages, model, reply)
        return TextGenerationResult(content, self.provider_id, model, cost, cut_off)

    def _why_cut_off(self, finish_reason: Optional[str]) -> Optional[LivingStoryworldError]:
        """finish_reason is what OpenAI calls it. None means that the reply just stopped coming."""
        if finish_reason is None:
            return LivingStoryworldError(f"{self.provider_name} closed the connection before the end")
        if finish_reason == "content_filter":
            return ContentPolicyError(self.provider_name)
        if finish_reason in {"length", "max_tokens", "model_length"}:
            return self._out_of_room()
        if finish_reason in GOOD_ENDINGS:
            return None
        return LivingStoryworldError(f"{self.provider_name} stopped before the end and gave this reason: {finish_reason}")

    def _out_of_room(self) -> LivingStoryworldError:
        return LivingStoryworldError(
            f"{self.provider_name} reached its output limit before finishing",
            help_text="Choose a shorter chapter, turn reasoning off in Settings or raise the model's output limit",
        )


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
        return self._result(reply, finish_reason, model_name, messages, usage)

    @staticmethod
    def _send(client, request: dict, on_text) -> tuple[str, Optional[str], Optional[tuple[int, int]]]:
        """Return the reply, why it ended and its (input, output) token counts."""
        if on_text is None:
            response = client.chat.completions.create(**request)
            choice, usage = response.choices[0], response.usage
            tokens = (usage.prompt_tokens, usage.completion_tokens) if usage else None
            return choice.message.content or "", choice.finish_reason, tokens
        reply, finish_reason, received = "", None, 0
        with client.chat.completions.create(**request, stream=True) as chunks:
            for chunk in chunks:
                # Some servers send empty pieces for as long as the model thinks.
                received += 1
                if received > LONGEST_REASONING:
                    raise endless_reply()
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                finish_reason = choice.finish_reason or finish_reason
                reply += choice.delta.content or ""
                # Servers send the reasoning in a field of its own, which has two names, or as part of the reply.
                fields = ("content", "reasoning_content", "reasoning")
                received += sum(len(getattr(choice.delta, name, None) or "") for name in fields)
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
        reply, usage, ending = "", None, None
        # The library's own default, v1, has no preview models and no "latest" names.
        options = types.HttpOptions(api_version="v1beta", timeout=120_000)
        with genai.Client(api_key=self.api_key, http_options=options) as client:
            if on_text is None:
                response = client.models.generate_content(model=model_name, contents=contents, config=config)
                reply, usage, ending = response.text or "", response.usage_metadata, self._ending(response)
            else:
                for chunk in client.models.generate_content_stream(
                    model=model_name, contents=contents, config=config
                ):
                    reply += chunk.text or ""
                    usage = chunk.usage_metadata or usage
                    ending = self._ending(chunk) or ending
                    on_text(reply)
        if not reply:
            raise ValueError("Gemini returned no story. The request may have been blocked; try a different premise.")
        tokens = None
        if usage and usage.prompt_token_count is not None:
            tokens = (usage.prompt_token_count, (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
        return self._result(reply, ending, model_name, messages, tokens)

    @staticmethod
    def _ending(response) -> Optional[str]:
        """Gemini's finish reason in OpenAI's words. Most of the others are about its content rules."""
        reason = response.candidates[0].finish_reason if response.candidates else None
        return {"STOP": "stop", "MAX_TOKENS": "length"}.get(reason.name, "content_filter") if reason else None


def get_text_provider(
    provider_name: str, api_key: Optional[str] = None, settings: Optional[UserSettings] = None
) -> TextProvider:
    """Create a provider by its catalog key. Without an api_key it reads the environment.

    Local servers are described in settings, the saved ones if there are none.
    """
    from .local import LocalProvider, OllamaProvider

    providers: dict[str, Callable[..., TextProvider]] = {
        "ollama": partial(OllamaProvider, settings=settings),
        "local": partial(LocalProvider, settings=settings),
        "openai": OpenAIProvider,
        "gemini": GeminiProvider,
        "openrouter": OpenRouterProvider,
    }
    provider_class = providers.get(provider_name.lower())
    if not provider_class:
        raise ValueError(
            f"Unknown text provider: {provider_name}. Available providers: {', '.join(providers)}"
        )
    return provider_class(api_key=api_key)
