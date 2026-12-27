"""Tests for settings management."""
import json
import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from living_storyworld.settings import (
    UserSettings,
    get_api_key_for_provider,
    get_available_text_providers,
    load_user_settings,
    save_user_settings,
)
from living_storyworld.webapp import app


class TestUserSettings:
    """Test UserSettings dataclass."""

    def test_default_settings(self):
        """Test default settings values."""
        settings = UserSettings()
        assert settings.text_provider == "ollama"
        assert settings.image_provider == "none"
        assert settings.default_style_pack == "storybook-ink"
        assert settings.global_instructions is None

    def test_settings_with_custom_values(self):
        """Test creating settings with custom values."""
        settings = UserSettings(
            text_provider="openai",
            openai_api_key="test-key",
            global_instructions="Be creative",
        )
        assert settings.text_provider == "openai"
        assert settings.openai_api_key == "test-key"
        assert settings.global_instructions == "Be creative"


class TestLoadUserSettings:
    """Test loading user settings."""

    def test_load_nonexistent_file(self, tmp_path, monkeypatch):
        """Test loading when config file doesn't exist."""
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")

        settings = load_user_settings()

        assert isinstance(settings, UserSettings)
        assert settings.text_provider == "ollama"  # Default

    def test_load_valid_config(self, tmp_path, monkeypatch):
        """Test loading valid config file."""
        config_path = tmp_path / "config.json"
        config_data = {
            "text_provider": "openai",
            "openai_api_key": "test-key-123",
            "global_instructions": "Test instructions",
            "default_style_pack": "pixel-rpg",
        }
        config_path.write_text(json.dumps(config_data))

        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = load_user_settings()

        assert settings.text_provider == "openai"
        assert settings.openai_api_key == "test-key-123"
        assert settings.global_instructions == "Test instructions"
        assert settings.default_style_pack == "pixel-rpg"

    def test_load_corrupted_json(self, tmp_path, monkeypatch):
        """Test loading corrupted JSON returns defaults."""
        config_path = tmp_path / "config.json"
        config_path.write_text("{invalid json")

        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = load_user_settings()

        # Should return defaults when JSON is invalid
        assert isinstance(settings, UserSettings)
        assert settings.text_provider == "ollama"

    def test_load_with_extra_fields(self, tmp_path, monkeypatch):
        """Test loading config with unknown fields (should ignore them)."""
        config_path = tmp_path / "config.json"
        config_data = {
            "text_provider": "gemini",
            "unknown_field": "should be ignored",
            "another_unknown": 123,
        }
        config_path.write_text(json.dumps(config_data))

        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = load_user_settings()

        assert settings.text_provider == "gemini"
        assert not hasattr(settings, "unknown_field")

    def test_removed_services_go_back_to_the_defaults(self, tmp_path, monkeypatch):
        """Settings saved by 1.0.2 with services the app no longer has."""
        config_path = tmp_path / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "text_provider": "groq",
                    "groq_api_key": "old-key",
                    "default_text_model": "llama-3.3-70b-versatile",
                    "image_provider": "pollinations",
                    "default_image_model": "flux",
                    "default_preset": "noir-mystery",
                }
            )
        )
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = load_user_settings()

        assert (settings.text_provider, settings.default_text_model) == ("ollama", "")
        assert (settings.image_provider, settings.default_image_model) == ("none", "")
        assert settings.default_preset == "noir-mystery"

    def test_a_wrong_value_only_costs_that_setting(self, tmp_path, monkeypatch):
        config_path = tmp_path / "config.json"
        saved = {"local_context_tokens": "automatic", "default_preset": None, "text_provider": "gemini", "gemini_api_key": "key"}
        config_path.write_text(json.dumps(saved))
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)
        assert load_user_settings() == UserSettings(text_provider="gemini", gemini_api_key="key")

    @pytest.mark.parametrize(
        "name, value",
        [
            ("local_context_tokens", -1),
            ("local_context_tokens", 100),
            ("local_context_tokens", True),
            ("local_reasoning_effort", "junk"),
            ("default_style_pack", "finger-paint"),
            ("default_preset", "western"),
            ("reader_font_size", "huge"),
            ("reader_colors", "other"),
        ],
    )
    def test_a_value_nobody_can_choose_goes_back_to_the_default(self, tmp_path, monkeypatch, name, value):
        config_path = tmp_path / "config.json"
        config_path.write_text(json.dumps({name: value, "speech_voice": "bm_george"}))
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)
        assert load_user_settings() == UserSettings(speech_voice="bm_george")

    @pytest.mark.parametrize("saved, now", [("Georgia", "literata"), ("sans-serif", "figtree"), ("georgia", "georgia")])
    def test_fonts_from_before_the_new_look(self, tmp_path, monkeypatch, saved, now):
        config_path = tmp_path / "config.json"
        config_path.write_text(json.dumps({"reader_font_family": saved}))
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)
        assert load_user_settings().reader_font_family == now


class TestSaveUserSettings:
    """Test saving user settings."""

    def test_save_new_config(self, tmp_path, monkeypatch):
        """Test saving config when file doesn't exist."""
        config_path = tmp_path / "config.json"
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = UserSettings(
            text_provider="openai",
            openai_api_key="test-key",
            global_instructions="Custom instructions",
        )

        save_user_settings(settings)

        assert config_path.exists()
        loaded_data = json.loads(config_path.read_text())
        assert loaded_data["text_provider"] == "openai"
        assert loaded_data["openai_api_key"] == "test-key"
        assert loaded_data["global_instructions"] == "Custom instructions"

    def test_save_updates_existing(self, tmp_path, monkeypatch):
        """Test saving updates existing config."""
        config_path = tmp_path / "config.json"
        config_path.write_text(json.dumps({"text_provider": "old"}))

        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = UserSettings(text_provider="new")
        save_user_settings(settings)

        loaded_data = json.loads(config_path.read_text())
        assert loaded_data["text_provider"] == "new"

    def test_a_damaged_file_is_kept_when_settings_are_saved(self, tmp_path, monkeypatch):
        config_path = tmp_path / "config.json"
        config_path.write_text('{"openai_api_key": "key",')
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)
        save_user_settings(load_user_settings())
        assert "key" in (tmp_path / "config.damaged.json").read_text()
        assert load_user_settings() == UserSettings()

    def test_a_failed_save_keeps_the_settings_from_before(self, tmp_path, monkeypatch):
        config_path = tmp_path / "config.json"
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)
        save_user_settings(UserSettings(default_preset="noir-mystery"))
        with patch("living_storyworld.storage.os.replace", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                save_user_settings(UserSettings())
        assert load_user_settings().default_preset == "noir-mystery"
        if os.name == "posix":
            assert config_path.stat().st_mode & 0o777 == 0o600

    def test_save_creates_directory(self, tmp_path, monkeypatch):
        """Test saving creates parent directory if needed."""
        config_path = tmp_path / "subdir" / "config.json"
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        settings = UserSettings()
        save_user_settings(settings)

        assert config_path.exists()
        assert config_path.parent.is_dir()

    def test_save_roundtrip(self, tmp_path, monkeypatch):
        """Test save and load roundtrip."""
        config_path = tmp_path / "config.json"
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", config_path)

        original = UserSettings(
            text_provider="openrouter",
            openrouter_api_key="key-123",
            default_preset="noir-mystery",
            reader_font_size="large",
        )

        save_user_settings(original)
        loaded = load_user_settings()

        assert loaded.text_provider == original.text_provider
        assert loaded.openrouter_api_key == original.openrouter_api_key
        assert loaded.default_preset == original.default_preset
        assert loaded.reader_font_size == original.reader_font_size


class TestGetAPIKeyForProvider:
    """Test getting API keys for specific providers."""

    def test_get_key_from_env(self, monkeypatch):
        """Test getting key from environment."""
        monkeypatch.setenv("OPENAI_API_KEY", "env-key")

        settings = UserSettings(openai_api_key="settings-key")
        key = get_api_key_for_provider("openai", settings)

        # Environment should take precedence
        assert key == "env-key"

    def test_get_key_from_settings(self):
        """Test getting key from settings when not in env."""
        settings = UserSettings(gemini_api_key="settings-key")
        key = get_api_key_for_provider("gemini", settings)

        assert key == "settings-key"

    def test_get_key_for_all_providers(self):
        """Test getting keys for all supported providers."""
        settings = UserSettings(
            openai_api_key="openai-key",
            gemini_api_key="gemini-key",
            openrouter_api_key="or-key",
            horde_api_key="horde-key",
            local_api_key="local-key",
        )

        assert get_api_key_for_provider("openai", settings) == "openai-key"
        assert get_api_key_for_provider("gemini", settings) == "gemini-key"
        assert get_api_key_for_provider("openrouter", settings) == "or-key"
        assert get_api_key_for_provider("horde", settings) == "horde-key"
        assert get_api_key_for_provider("local", settings) == "local-key"

    def test_get_key_unknown_provider(self):
        """Test getting key for unknown provider returns None."""
        settings = UserSettings()
        key = get_api_key_for_provider("unknown-provider", settings)

        assert key is None


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")
    return tmp_path / "config.json"


def test_a_key_is_not_used_when_saving_it_failed(settings_file):
    client = TestClient(app, raise_server_exceptions=False)
    with patch("living_storyworld.settings.write_json", side_effect=OSError("No space left on device")):
        assert client.put("/api/settings", json={"openai_api_key": "sk-" + "a" * 20}).status_code == 500
    assert get_api_key_for_provider("openai") is None


def test_a_key_from_the_environment_is_never_saved_or_deleted(settings_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "from-the-environment")
    client = TestClient(app)
    assert client.put("/api/settings", json={"openai_api_key": "sk-" + "a" * 20}).status_code == 200
    settings = client.get("/api/settings").json()
    assert settings["has_openai_key"] and settings["key_variables"] == {"openai": "OPENAI_API_KEY"}
    assert get_api_key_for_provider("openai") == "from-the-environment"
    assert "from-the-environment" not in settings_file.read_text(encoding="utf-8")

    client.post("/api/settings/clear-keys")
    assert load_user_settings().openai_api_key is None
    assert get_api_key_for_provider("openai") == "from-the-environment"


class TestGetAvailableTextProviders:
    """Test getting list of available text providers."""

    def test_no_providers_configured(self):
        """Test when no API keys are configured."""
        settings = UserSettings(text_provider="gemini")
        providers = get_available_text_providers(settings)

        assert providers == []

    def test_single_provider(self):
        """Test with single provider configured."""
        settings = UserSettings(
            text_provider="gemini",
            gemini_api_key="test-key",
        )
        providers = get_available_text_providers(settings)

        assert providers == ["gemini"]

    def test_saved_keys_do_not_enable_other_providers(self):
        """Only the chosen service may receive a generation request."""
        settings = UserSettings(
            text_provider="openai",
            openai_api_key="openai-key",
            gemini_api_key="gemini-key",
        )
        providers = get_available_text_providers(settings)

        # Saving several keys must not implicitly permit fallback to another service.
        assert providers == ["openai"]
