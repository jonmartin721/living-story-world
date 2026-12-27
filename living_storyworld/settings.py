from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional, get_type_hints

from dotenv import load_dotenv

from .config import STYLE_PACKS
from .presets import PRESETS
from .providers.catalog import IMAGE_PROVIDERS, TEXT_PROVIDERS
from .storage import read_json, read_text, write_json

# Load environment variables from .env file if present
load_dotenv()

def _config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "living_storyworld"
    return Path.home() / ".config" / "living_storyworld"


CONFIG_PATH = _config_dir() / "config.json"

# The settings with a few values to choose from
CHOICES = {
    "local_reasoning_effort": {"default", "none", "low", "medium", "high"},
    "default_style_pack": set(STYLE_PACKS),
    "default_preset": set(PRESETS),
    "reader_font_family": {"literata", "georgia", "figtree"},
    "reader_font_size": {"small", "medium", "large", "xl"},
    "reader_colors": {"pictures", "dark", "light"},
}
FONTS_BEFORE_3 = {"Georgia": "literata", "sans-serif": "figtree"}
SMALLEST_CONTEXT, LARGEST_CONTEXT = 2048, 1_048_576

# Where a service's key is saved, and the environment variable that is used before it
API_KEYS = {
    "openai": ("openai_api_key", "OPENAI_API_KEY"),
    "openrouter": ("openrouter_api_key", "OPENROUTER_API_KEY"),
    "gemini": ("gemini_api_key", "GEMINI_API_KEY"),
    "local": ("local_api_key", "LOCAL_API_KEY"),
    "horde": ("horde_api_key", "HORDE_API_KEY"),
}


@dataclass
class UserSettings:
    text_provider: str = "ollama"
    image_provider: str = "none"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    local_base_url: str = "http://127.0.0.1:1234/v1"
    local_api_key: Optional[str] = None
    local_reasoning_effort: str = "none"
    local_context_tokens: int = 0  # 0 follows the server
    comfyui_base_url: str = "http://127.0.0.1:8188"
    comfyui_workflow: str = ""
    comfyui_prompt_node: str = ""
    speech_base_url: str = "http://127.0.0.1:8880/v1"
    speech_voice: str = ""  # Empty uses the server's first voice

    # API keys for various providers
    openai_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    horde_api_key: Optional[str] = None

    # Global instructions (apply to all worlds)
    global_instructions: Optional[str] = None

    # Default preferences
    default_style_pack: str = "storybook-ink"
    default_preset: str = "cozy-adventure"
    default_text_model: str = ""
    default_image_model: str = ""
    default_maturity_level: str = "general"

    # Reader preferences
    reader_font_family: str = "literata"
    reader_font_size: str = "medium"
    reader_colors: str = "pictures"


def load_user_settings() -> UserSettings:
    """Load user settings from config file.

    Returns default settings if file doesn't exist or is corrupted.
    """
    try:
        if CONFIG_PATH.exists():
            data = json.loads(read_text(CONFIG_PATH))
            return _up_to_date(UserSettings(**_usable(data)))
    except Exception as e:
        logging.error(f"Unexpected error loading settings: {e}")

    return UserSettings()


def is_context_size(value: int) -> bool:
    return value == 0 or SMALLEST_CONTEXT <= value <= LARGEST_CONTEXT


def _is_valid(name: str, value: object) -> bool:
    if name == "local_context_tokens":
        return is_context_size(value)  # type: ignore[arg-type]
    return name not in CHOICES or value in CHOICES[name]


def _usable(data: dict) -> dict:
    """The settings this version knows. One with a value it can't use goes back to its default."""
    font = FONTS_BEFORE_3.get(str(data.get("reader_font_family")))
    if font:
        data = {**data, "reader_font_family": font}
    usable = {}
    for name, kind in get_type_hints(UserSettings).items():
        if name not in data:
            continue
        if isinstance(data[name], kind) and _is_valid(name, data[name]):
            usable[name] = data[name]
        else:
            logging.warning("Ignored the setting %s: %r is not valid", name, data[name])
    return usable


def _up_to_date(s: UserSettings) -> UserSettings:
    """Go back to the defaults if the file names a service the app no longer has."""
    if s.text_provider not in TEXT_PROVIDERS:
        s.text_provider, s.default_text_model = UserSettings.text_provider, ""
    if s.image_provider not in IMAGE_PROVIDERS:
        s.image_provider, s.default_image_model = UserSettings.image_provider, ""
    return s


def save_user_settings(s: UserSettings) -> None:
    """Save user settings to config file.

    API keys are stored in plain text. On macOS and Linux only the user can read the file.
    """
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if CONFIG_PATH.exists() and not isinstance(read_json(CONFIG_PATH), dict):
        # It may still have the user's API keys.
        CONFIG_PATH.replace(CONFIG_PATH.with_name("config.damaged.json"))
    write_json(CONFIG_PATH, asdict(s))


def get_api_key_for_provider(
    provider: str, settings: Optional[UserSettings] = None
) -> Optional[str]:
    """Get API key for a specific provider from settings or environment.

    Args:
        provider: Provider name (e.g., "openai", "openrouter", "horde")
        settings: Optional UserSettings instance (loads if not provided)

    Returns:
        API key string or None if not found
    """
    if provider not in API_KEYS:
        return None
    setting, variable = API_KEYS[provider]
    return os.environ.get(variable) or getattr(settings or load_user_settings(), setting)


def get_available_text_providers(settings: Optional[UserSettings] = None) -> list[str]:
    """The selected text provider, or nothing if it still needs an API key."""
    s = settings or load_user_settings()

    # A saved key is not permission to switch providers or start billing.
    if s.text_provider in {"ollama", "local"} or get_api_key_for_provider(s.text_provider, s):
        return [s.text_provider]
    return []
