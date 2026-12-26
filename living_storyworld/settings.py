from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

from .providers.catalog import IMAGE_PROVIDERS, TEXT_PROVIDERS

# Load environment variables from .env file if present
load_dotenv()

def _config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "living_storyworld"
    return Path.home() / ".config" / "living_storyworld"


CONFIG_PATH = _config_dir() / "config.json"


READER_FONTS = {"literata", "georgia", "figtree"}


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
    reader_font_family: str = "literata"  # literata, georgia or figtree
    reader_font_size: str = "medium"  # small, medium, large, xl
    reader_colors: str = "pictures"  # pictures, dark or light


def load_user_settings() -> UserSettings:
    """Load user settings from config file.

    Returns default settings if file doesn't exist or is corrupted.
    """
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            # Filter out unknown fields to support forward compatibility
            valid_fields = {f.name for f in UserSettings.__dataclass_fields__.values()}
            filtered_data = {k: v for k, v in data.items() if k in valid_fields}
            return _up_to_date(UserSettings(**filtered_data))
    except json.JSONDecodeError as e:
        logging.warning(f"Failed to parse settings file {CONFIG_PATH}: {e}")
    except Exception as e:
        logging.error(f"Unexpected error loading settings: {e}")

    return UserSettings()


def _up_to_date(s: UserSettings) -> UserSettings:
    """Go back to the defaults if the file names a service or a font the app no longer has."""
    if s.text_provider not in TEXT_PROVIDERS:
        s.text_provider, s.default_text_model = UserSettings.text_provider, ""
    if s.image_provider not in IMAGE_PROVIDERS:
        s.image_provider, s.default_image_model = UserSettings.image_provider, ""
    if s.reader_font_family not in READER_FONTS:
        s.reader_font_family = "figtree" if s.reader_font_family == "sans-serif" else UserSettings.reader_font_family
    return s


def save_user_settings(s: UserSettings) -> None:
    """Save user settings to config file.

    SECURITY WARNING: API keys stored in plain text. Attempts to set
    file permissions to 0o600 (user read/write only) but logs warning if fails.
    """
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)

    try:
        # Using 0o600 for security but this doesn't work great on Windows
        # TODO: investigate better cross-platform solution
        if not CONFIG_PATH.exists():
            CONFIG_PATH.touch(mode=0o600)
        CONFIG_PATH.chmod(0o600)
    except Exception as e:
        logging.warning(
            f"Failed to set restrictive permissions (0o600) on {CONFIG_PATH}: {e}. "
            "API keys may be readable by other users on this system!"
        )

    CONFIG_PATH.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")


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
    s = settings or load_user_settings()

    # Check environment first, then settings
    key_map = {
        "horde": (os.environ.get("HORDE_API_KEY"), s.horde_api_key),
        "openai": (os.environ.get("OPENAI_API_KEY"), s.openai_api_key),
        "openrouter": (os.environ.get("OPENROUTER_API_KEY"), s.openrouter_api_key),
        "gemini": (os.environ.get("GEMINI_API_KEY"), s.gemini_api_key),
        "local": (os.environ.get("LOCAL_API_KEY"), s.local_api_key),
    }

    env_key, settings_key = key_map.get(provider, (None, None))
    return env_key or settings_key


def get_available_text_providers(settings: Optional[UserSettings] = None) -> list[str]:
    """The selected text provider, or nothing if it still needs an API key."""
    s = settings or load_user_settings()

    # A saved key is not permission to switch providers or start billing.
    if s.text_provider in {"ollama", "local"} or get_api_key_for_provider(s.text_provider, s):
        return [s.text_provider]
    return []
