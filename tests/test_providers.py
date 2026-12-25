"""Tests to verify provider selection is honored correctly.

These tests ensure that when users select a specific provider, that provider
is actually used for generation (not defaulting to a different one).
"""
import base64
import io
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image

from living_storyworld.providers.catalog import IMAGE_PROVIDERS, TEXT_PROVIDERS
from living_storyworld.providers.horde import HordeImageProvider
from living_storyworld.providers.image import OpenAIImageProvider, get_image_provider
from living_storyworld.providers.text import (
    GeminiProvider,
    OpenAIProvider,
    OpenRouterProvider,
    get_text_provider,
)
from living_storyworld.settings import UserSettings


class TestTextProviderSelection:
    """Test that text provider factory returns correct provider types."""

    def test_openai_provider_selection(self):
        """Test selecting OpenAI provider returns OpenAIProvider instance."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
            provider = get_text_provider("openai")
            assert isinstance(provider, OpenAIProvider)
            assert provider.provider_name == "OpenAI"

    def test_openrouter_provider_selection(self):
        """Test selecting OpenRouter provider returns OpenRouterProvider instance."""
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test-key'}):
            provider = get_text_provider("openrouter")
            assert isinstance(provider, OpenRouterProvider)
            assert provider.provider_name == "OpenRouter"

    def test_gemini_provider_selection(self):
        """Test selecting Gemini provider returns GeminiProvider instance."""
        with patch.dict('os.environ', {'GEMINI_API_KEY': 'test-key'}):
            provider = get_text_provider("gemini")
            assert isinstance(provider, GeminiProvider)
            assert provider.provider_name == "Gemini"

    def test_case_insensitive_provider_name(self):
        """Test provider selection is case-insensitive."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
            provider1 = get_text_provider("openai")
            provider2 = get_text_provider("OPENAI")
            provider3 = get_text_provider("OpenAI")
            assert isinstance(provider1, OpenAIProvider)
            assert isinstance(provider2, OpenAIProvider)
            assert isinstance(provider3, OpenAIProvider)

    def test_invalid_provider_name_raises_error(self):
        """Test that invalid provider name raises ValueError."""
        with pytest.raises(ValueError, match="Unknown text provider"):
            get_text_provider("invalid_provider")

    def test_provider_with_explicit_api_key(self):
        """Test passing API key directly to provider."""
        provider = get_text_provider("openai", api_key="explicit-key")
        assert isinstance(provider, OpenAIProvider)
        assert provider.api_key == "explicit-key"


class TestImageProviderSelection:
    """Test that image provider factory returns correct provider types."""

    @pytest.mark.parametrize("name, provider_class", [("openai", OpenAIImageProvider), ("Horde", HordeImageProvider)])
    def test_image_provider_selection(self, name, provider_class):
        provider = get_image_provider(name, api_key="explicit-key")
        assert isinstance(provider, provider_class)
        assert provider.api_key == "explicit-key"

    def test_invalid_image_provider_name_raises_error(self):
        """Test that invalid image provider name raises ValueError."""
        with pytest.raises(ValueError, match="Unknown image provider"):
            get_image_provider("invalid_provider")


class TestProviderGeneration:
    """Test that provider generation methods return expected types."""

    def test_text_provider_returns_result_with_metadata(self):
        """Test text generation includes provider metadata."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'}):
            provider = get_text_provider("openai")

            # Mock the actual API call
            with patch.object(provider, 'generate') as mock_generate:
                from living_storyworld.providers.text import TextGenerationResult
                mock_generate.return_value = TextGenerationResult(
                    content="Test response",
                    provider="OpenAI",
                    model="gpt-4",
                    estimated_cost=0.01
                )

                result = provider.generate([{"role": "user", "content": "test"}])

                assert result.provider == "OpenAI"
                assert result.content == "Test response"
                assert hasattr(result, 'model')
                assert hasattr(result, 'estimated_cost')

    def test_providers_have_default_models(self):
        """Test all providers have default models."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test'}):
            openai = get_text_provider("openai")
            assert openai.get_default_model() is not None
            assert isinstance(openai.get_default_model(), str)
            assert len(openai.get_default_model()) > 0


class TestProviderAPIKeyHandling:
    """Test API key handling across providers."""

    def test_provider_raises_error_without_api_key(self):
        """Test providers raise error when API key is missing."""
        with patch.dict('os.environ', {}, clear=True):
            with pytest.raises(RuntimeError, match="API key not found"):
                get_text_provider("openai")

    def test_provider_accepts_env_var_api_key(self):
        """Test providers can get API key from environment."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'env-key'}):
            provider = get_text_provider("openai")
            assert provider.api_key == "env-key"

    def test_explicit_key_overrides_env_var(self):
        """Test explicit API key parameter overrides environment variable."""
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'env-key'}):
            provider = get_text_provider("openai", api_key="explicit-key")
            assert provider.api_key == "explicit-key"


@pytest.mark.parametrize("model", ["gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-4o-mini", "gpt-3.5-turbo"])
def test_openai_uses_supported_sampling_parameters(model):
    from unittest.mock import MagicMock

    from living_storyworld.providers.text import OpenAIProvider

    choice = SimpleNamespace(message=SimpleNamespace(content="Story"), finish_reason="stop")
    response = SimpleNamespace(choices=[choice], usage=None)
    with patch("openai.OpenAI") as client:
        client.return_value = MagicMock()
        client.return_value.chat.completions.create.return_value = response
        OpenAIProvider(api_key="test-key").generate([{"role": "user", "content": "Story"}], temperature=0.7, model=model)
    options = client.return_value.chat.completions.create.call_args.kwargs
    if model.startswith("gpt-5"):
        assert "temperature" not in options
    else:
        assert options["temperature"] == 0.7


def test_every_service_in_settings_can_be_created(monkeypatch):
    workflow = '{"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "A scene"}}}'
    settings = UserSettings(comfyui_workflow=workflow, comfyui_prompt_node="1")
    monkeypatch.setattr("living_storyworld.settings.load_user_settings", lambda: settings)
    for name in TEXT_PROVIDERS:
        assert get_text_provider(name, api_key="test-key").provider_id == name
    for name in set(IMAGE_PROVIDERS) - {"none"}:
        assert get_image_provider(name, api_key="test-key")


@pytest.mark.parametrize("aspect_ratio, size", [("16:9", "1536x1024"), ("1:1", "1024x1024"), ("9:16", "1024x1536")])
def test_openai_illustration_is_saved(tmp_path, aspect_ratio, size):
    data = io.BytesIO()
    Image.new("RGB", (4, 4), "green").save(data, format="PNG")
    reply = SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(data.getvalue()).decode())])
    path = tmp_path / "scenes" / "scene.png"
    with patch("openai.OpenAI") as client:
        images = client.return_value.__enter__.return_value.images
        images.generate.return_value = reply
        result = OpenAIImageProvider(api_key="test-key").generate("A lantern", path, aspect_ratio)
    assert images.generate.call_args.kwargs["size"] == size
    assert path.read_bytes() == data.getvalue()
    assert (result.provider, result.model) == ("openai", "gpt-image-1-mini")


def test_openai_illustration_that_is_not_an_image_is_not_saved(tmp_path):
    reply = SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(b"not an image").decode())])
    with patch("openai.OpenAI") as client:
        client.return_value.__enter__.return_value.images.generate.return_value = reply
        with pytest.raises(RuntimeError, match="invalid image"):
            OpenAIImageProvider(api_key="test-key").generate("A lantern", tmp_path / "scene.png")
    assert not (tmp_path / "scene.png").exists()
