from __future__ import annotations

import os
from typing import Optional

import requests
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

from ..exceptions import LivingStoryworldError, describe_error
from ..narration import read_sample
from ..providers.catalog import (
    IMAGE_PROVIDERS,
    REVIEWED_ON,
    TEXT_PROVIDERS,
    default_model,
)
from ..providers.discovery import SERVERS, find_servers, is_comfyui
from ..providers.local import LocalServer, validate_local_url
from ..providers.local_image import find_klein, missing_klein, validate_workflow
from ..providers.speech import SpeechProvider, SpeechServer
from ..settings import (
    API_KEYS,
    READER_FONTS,
    get_api_key_for_provider,
    load_user_settings,
    save_user_settings,
)
from ..storage import WORLDS_DIR

router = APIRouter(prefix="/api/settings", tags=["settings"])

# What each service is called in an error, and how its keys begin
KEY_FORMATS = {
    "openai": ("OpenAI", "sk-"),
    "openrouter": ("OpenRouter", "sk-or-"),
    "gemini": ("Gemini", None),
    "local": ("Local server", None),
    "horde": ("AI Horde", None),
}


def validate_api_key(
    key: str,
    provider: str,
    prefix: Optional[str] = None,
    min_length: int = 20,
    max_length: int = 200,
) -> str:
    """Validate API key format.

    Args:
        key: The API key to validate
        provider: Provider name (for error messages)
        prefix: Expected key prefix (e.g., "sk-" for OpenAI)
        min_length: Minimum acceptable key length
        max_length: Maximum acceptable key length

    Returns:
        The validated key (stripped of whitespace)

    Raises:
        HTTPException: If key format is invalid
    """
    key = key.strip()

    if not key:
        raise HTTPException(
            status_code=400, detail=f"{provider} API key cannot be empty"
        )

    if len(key) < min_length:
        raise HTTPException(
            status_code=400,
            detail=f"{provider} API key too short (minimum {min_length} characters)",
        )

    if len(key) > max_length:
        raise HTTPException(
            status_code=400,
            detail=f"{provider} API key too long (maximum {max_length} characters)",
        )

    if prefix and not key.startswith(prefix):
        raise HTTPException(
            status_code=400, detail=f"{provider} API key must start with '{prefix}'"
        )

    return key


class SettingsResponse(BaseModel):
    # Provider selections
    text_provider: str
    image_provider: str

    # API key status (masked)
    has_openai_key: bool
    has_openrouter_key: bool
    has_gemini_key: bool
    has_local_key: bool
    has_horde_key: bool
    key_variables: dict[str, str]  # The environment variable of each service whose key comes from one
    comfyui_base_url: str
    comfyui_workflow: str
    comfyui_prompt_node: str
    speech_base_url: str
    speech_voice: str
    ollama_base_url: str
    local_base_url: str
    local_reasoning_effort: str
    local_context_tokens: int

    # Global instructions and defaults
    global_instructions: Optional[str]
    default_style_pack: str
    default_preset: str
    default_text_model: str
    default_image_model: str

    # Reader preferences
    reader_font_family: str
    reader_font_size: str
    reader_colors: str

    worlds_folder: str


class SettingsUpdateRequest(BaseModel):
    # Provider selections
    text_provider: Optional[str] = Field(None, max_length=50)
    image_provider: Optional[str] = Field(None, max_length=50)

    # API keys
    openai_api_key: Optional[str] = Field(None, max_length=200)
    openrouter_api_key: Optional[str] = Field(None, max_length=200)
    gemini_api_key: Optional[str] = Field(None, max_length=200)
    local_api_key: Optional[str] = Field(None, max_length=200)
    horde_api_key: Optional[str] = Field(None, max_length=200)
    comfyui_base_url: Optional[str] = Field(None, max_length=500)
    comfyui_workflow: Optional[str] = Field(None, max_length=1000000)
    comfyui_prompt_node: Optional[str] = Field(None, max_length=100)
    speech_base_url: Optional[str] = Field(None, max_length=500)
    speech_voice: Optional[str] = Field(None, max_length=200)
    ollama_base_url: Optional[str] = Field(None, max_length=500)
    local_base_url: Optional[str] = Field(None, max_length=500)
    local_reasoning_effort: Optional[str] = Field(None, max_length=20)
    local_context_tokens: Optional[int] = Field(None, ge=0, le=1_048_576)

    # Global instructions and defaults
    global_instructions: Optional[str] = Field(None, max_length=10000)
    default_style_pack: Optional[str] = Field(None, max_length=100)
    default_preset: Optional[str] = Field(None, max_length=100)
    default_text_model: Optional[str] = Field(None, max_length=500)
    default_image_model: Optional[str] = Field(None, max_length=500)

    # Reader preferences
    reader_font_family: Optional[str] = Field(None, max_length=50)
    reader_font_size: Optional[str] = Field(None, max_length=20)
    reader_colors: Optional[str] = Field(None, max_length=20)

    @field_validator("local_context_tokens")
    @classmethod
    def _room_for_a_chapter(cls, value: Optional[int]) -> Optional[int]:
        if value and value < 2048:
            raise ValueError("Use at least 2,048 tokens, or 0 to follow the server.")
        return value


@router.get("", response_model=SettingsResponse)
async def get_settings():
    """Get current settings (API keys are masked)"""
    settings = load_user_settings()

    key_status = {f"has_{service}_key": bool(get_api_key_for_provider(service, settings)) for service in API_KEYS}

    return SettingsResponse(
        text_provider=settings.text_provider,
        image_provider=settings.image_provider,
        ollama_base_url=settings.ollama_base_url,
        local_base_url=settings.local_base_url,
        local_reasoning_effort=settings.local_reasoning_effort,
        local_context_tokens=settings.local_context_tokens,
        comfyui_base_url=settings.comfyui_base_url,
        comfyui_workflow=settings.comfyui_workflow,
        comfyui_prompt_node=settings.comfyui_prompt_node,
        speech_base_url=settings.speech_base_url,
        speech_voice=settings.speech_voice,
        **key_status,
        key_variables={service: variable for service, (_, variable) in API_KEYS.items() if os.environ.get(variable)},
        global_instructions=settings.global_instructions,
        default_style_pack=settings.default_style_pack,
        default_preset=settings.default_preset,
        default_text_model=settings.default_text_model,
        default_image_model=settings.default_image_model,
        reader_font_family=settings.reader_font_family,
        reader_font_size=settings.reader_font_size,
        reader_colors=settings.reader_colors,
        worlds_folder=str(WORLDS_DIR),
    )


@router.get("/providers")
async def get_provider_catalog():
    return {
        "text": TEXT_PROVIDERS,
        "image": IMAGE_PROVIDERS,
        "reviewed_on": REVIEWED_ON,
    }


@router.put("")
async def update_settings(request: SettingsUpdateRequest):
    """Update user settings"""
    settings = load_user_settings()

    if request.comfyui_base_url is not None:
        try:
            settings.comfyui_base_url = validate_local_url(
                request.comfyui_base_url, default_path=""
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if request.comfyui_workflow is not None or request.comfyui_prompt_node is not None:
        workflow = (
            request.comfyui_workflow
            if request.comfyui_workflow is not None
            else settings.comfyui_workflow
        )
        node = (
            request.comfyui_prompt_node
            if request.comfyui_prompt_node is not None
            else settings.comfyui_prompt_node
        )
        if workflow:
            try:
                validate_workflow(workflow, node)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        settings.comfyui_workflow, settings.comfyui_prompt_node = workflow, node
    for field in ("ollama_base_url", "local_base_url", "speech_base_url"):
        value = getattr(request, field)
        if value is not None:
            try:
                setattr(settings, field, validate_local_url(value))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    for kind, catalog in (("text", TEXT_PROVIDERS), ("image", IMAGE_PROVIDERS)):
        selected = getattr(request, f"{kind}_provider")
        if selected is not None and selected not in catalog:
            raise HTTPException(status_code=400, detail=f"Unknown {kind} provider")
        if (
            selected is not None
            and selected != getattr(settings, f"{kind}_provider")
            and getattr(request, f"default_{kind}_model") is None
        ):
            setattr(request, f"default_{kind}_model", default_model(selected, kind))
    for field, allowed in (
        ("local_reasoning_effort", {"default", "none", "low", "medium", "high"}),
        ("reader_font_family", READER_FONTS),
        ("reader_font_size", {"small", "medium", "large", "xl"}),
        ("reader_colors", {"pictures", "dark", "light"}),
    ):
        value = getattr(request, field)
        if value is not None and value not in allowed:
            raise HTTPException(
                status_code=400, detail=f"Invalid {field.replace('_', ' ')}"
            )
        if value is not None:
            setattr(settings, field, value)
    for service, (setting, _) in API_KEYS.items():
        value = getattr(request, setting)
        if value and value.strip():
            name, prefix = KEY_FORMATS[service]
            key = validate_api_key(value, name, prefix, min_length=1 if service == "local" else 20)
            setattr(settings, setting, key)

    if request.text_provider is not None:
        settings.text_provider = request.text_provider

    if request.image_provider is not None:
        settings.image_provider = request.image_provider

    if request.local_context_tokens is not None:
        settings.local_context_tokens = request.local_context_tokens

    if request.speech_voice is not None:
        settings.speech_voice = request.speech_voice

    if request.global_instructions is not None:
        settings.global_instructions = request.global_instructions

    if request.default_style_pack is not None:
        settings.default_style_pack = request.default_style_pack

    if request.default_preset is not None:
        settings.default_preset = request.default_preset

    if request.default_text_model is not None:
        settings.default_text_model = request.default_text_model

    if request.default_image_model is not None:
        settings.default_image_model = request.default_image_model

    if request.reader_font_family is not None:
        settings.reader_font_family = request.reader_font_family

    if request.reader_font_size is not None:
        settings.reader_font_size = request.reader_font_size

    if request.reader_colors is not None:
        settings.reader_colors = request.reader_colors

    save_user_settings(settings)

    return {"message": "Settings updated"}


class LocalConnectionRequest(BaseModel):
    provider: str
    base_url: str = Field(max_length=500)


@router.post("/comfyui")
def check_comfyui(request: LocalConnectionRequest):
    try:
        url = validate_local_url(request.base_url, default_path="")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not is_comfyui(url, timeout=8):
        raise HTTPException(
            status_code=400,
            detail="Could not reach ComfyUI. Start it and check the server address.",
        )
    try:
        missing = missing_klein(find_klein(url))
    except requests.RequestException as exc:
        raise HTTPException(status_code=400, detail="ComfyUI answered, but not with its list of models.") from exc
    return {"message": "Connected to ComfyUI", "missing": missing}


@router.post("/local-models")
def check_local_models(request: LocalConnectionRequest) -> LocalServer:
    if request.provider not in SERVERS:
        raise HTTPException(status_code=400, detail="Choose Ollama or a local server.")
    try:
        server = SERVERS[request.provider](base_url=request.base_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        return server.read_server()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{server.explain(exc).user_message}.") from exc


@router.post("/speech")
def check_speech(request: LocalConnectionRequest) -> SpeechServer:
    """The voices of a speech server."""
    try:
        return SpeechProvider(request.base_url, timeout=8).read_server()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=400, detail=f"{exc.user_message}.") from exc


@router.get("/speech/sample", response_class=Response)
def get_voice_sample(voice: str = Query("", max_length=200)) -> Response:
    try:
        return Response(read_sample(load_user_settings(), voice), media_type="audio/mpeg")
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc


class LocalServersResponse(BaseModel):
    text: list[LocalServer]
    comfyui: list[str]
    speech: list[SpeechServer]


@router.get("/local-servers")
def get_local_servers() -> LocalServersResponse:
    """The model servers, ComfyUI and speech servers that are running now."""
    text, comfyui, speech = find_servers(load_user_settings())
    return LocalServersResponse(text=text, comfyui=comfyui, speech=speech)


@router.post("/clear-keys")
async def clear_api_keys():
    """Delete the saved API keys. Those set in the environment stay."""
    settings = load_user_settings()
    for setting, _ in API_KEYS.values():
        setattr(settings, setting, None)
    save_user_settings(settings)

    return {"message": "All API keys cleared"}
