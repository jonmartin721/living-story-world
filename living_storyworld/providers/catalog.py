"""Curated starting points, with custom model IDs supported by each service."""

from typing import Any

REVIEWED_ON = "2026-09-21"


def model(id, name, note, input_price=None, output_price=None):
    return dict(
        id=id, name=name, note=note, input_price=input_price, output_price=output_price
    )


TEXT_PROVIDERS: dict[str, dict[str, Any]] = {
    "ollama": dict(
        name="Ollama · local",
        url="https://docs.ollama.com/quickstart",
        models=[
            model(
                "",
                "First installed local model",
                "No API bill. Runs on your computer; install a model in Ollama first.",
                0,
                0,
            ),
        ],
    ),
    "local": dict(
        name="Local OpenAI-compatible server",
        url="https://lmstudio.ai/docs/developer/openai-compat",
        models=[
            model(
                "",
                "First available local model",
                "LM Studio, vLLM, llama.cpp, NInfer, and compatible servers. No API bill.",
                0,
                0,
            ),
        ],
    ),
    "openai": dict(
        name="OpenAI",
        url="https://developers.openai.com/api/docs/models",
        models=[
            model("gpt-5.6-luna", "GPT-5.6 Luna", "Low-cost writing", 0.20, 1.20),
            model(
                "gpt-5.4-mini", "GPT-5.4 Mini", "More capable, higher cost", 0.75, 4.50
            ),
            model("gpt-5-mini", "GPT-5 Mini", "Previous generation", 0.25, 2.00),
        ],
    ),
    "gemini": dict(
        name="Google Gemini",
        url="https://ai.google.dev/gemini-api/docs/pricing",
        models=[
            model(
                "gemini-3.5-flash-lite",
                "Gemini 3.5 Flash-Lite",
                "Fast, with a limited free tier",
                0.30,
                2.50,
            ),
            model(
                "gemini-3.1-flash-lite",
                "Gemini 3.1 Flash-Lite",
                "Lower-cost alternative",
                0.25,
                1.50,
            ),
            model(
                "gemini-2.5-flash-lite",
                "Gemini 2.5 Flash-Lite",
                "Previous generation",
                0.10,
                0.40,
            ),
            model(
                "gemini-2.5-flash",
                "Gemini 2.5 Flash",
                "Previous generation",
                0.30,
                2.50,
            ),
        ],
    ),
    "openrouter": dict(
        name="OpenRouter",
        url="https://openrouter.ai/models",
        models=[
            model(
                "openrouter/free",
                "Free models router",
                "Uses available free models. Rate limits and model availability vary.",
                0,
                0,
            ),
            model(
                "openai/gpt-oss-120b", "GPT-OSS 120B", "Price varies by routed provider"
            ),
        ],
    ),
}

# Older versions saved a default like these into every world without its service. Most of the
# services are gone, so a world that still has one follows Settings.
OLD_TEXT_DEFAULTS = {
    "llama-3.3-70b-versatile",
    "meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo",
    "mistralai/Mistral-7B-Instruct-v0.3",
    "openai/gpt-oss-120b:cheapest",
    "openai/gpt-oss-120b:fastest",
    "openai/gpt-oss-20b",
    "z-ai/glm-4.6",
    "zai-org/GLM-5.3-Flash",
}

IMAGE_PROVIDERS: dict[str, dict[str, Any]] = {
    "none": dict(
        name="No illustrations",
        url="",
        models=[
            model(
                "",
                "Text only",
                "No image service, account, or charge. Illustrations can be enabled later.",
            ),
        ],
    ),
    "comfyui": dict(
        name="ComfyUI · local",
        billing="local",
        url="https://docs.comfy.org",
        models=[
            model(
                "workflow",
                "FLUX.2 klein or your own workflow",
                "Draws with FLUX.2 klein 4B unless you import a workflow for another model. Cloud API nodes in a workflow can incur charges.",
            ),
        ],
    ),
    "horde": dict(
        name="AI Horde",
        billing="free",
        url="https://aihorde.net",
        models=[
            model(
                "",
                "Any available model",
                "Free community image generation. Requires a free account key; queues and availability vary. Prompts are sent to volunteer workers.",
            ),
        ],
    ),
    "openai": dict(
        name="OpenAI",
        url="https://developers.openai.com/api/docs/models/gpt-image-1-mini",
        models=[
            model(
                "gpt-image-1-mini",
                "GPT Image Mini",
                "Low quality · about $0.006 per landscape image, plus prompt tokens",
            ),
        ],
    ),
}


for provider_id, provider in TEXT_PROVIDERS.items():
    provider["billing"] = (
        "local"
        if provider_id in {"ollama", "local"}
        else "free_tier" if provider_id in {"gemini", "openrouter"} else "paid"
    )

for provider_id, provider in IMAGE_PROVIDERS.items():
    provider.setdefault("billing", "disabled" if provider_id == "none" else "paid")


def default_model(provider: str, kind: str = "text") -> str:
    catalog = TEXT_PROVIDERS if kind == "text" else IMAGE_PROVIDERS
    return catalog[provider]["models"][0]["id"]


def text_cost(provider: str, model_id: str, input_tokens: int, output_tokens: int):
    """Estimate at published uncached standard rates; unknown is not free."""
    options = TEXT_PROVIDERS.get(provider, {}).get("models", [])
    option = next((item for item in options if item["id"] == model_id), None)
    if not option or option["input_price"] is None:
        return None
    return (
        input_tokens * option["input_price"] + output_tokens * option["output_price"]
    ) / 1_000_000
