"""Provider integration tests - testing real code paths with mocked SDK calls."""

import os
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest
from google.genai.types import FinishReason

from living_storyworld.providers.image import ImageGenerationResult, OpenAIImageProvider
from living_storyworld.providers.text import (
    GeminiProvider,
    OpenAIProvider,
    OpenRouterProvider,
    TextGenerationResult,
    get_text_provider,
)

# ============================================================================
# Text Provider Core Tests
# ============================================================================


class TestTextProviderCore:
    """Test text provider instantiation and basic methods."""

    def test_openai_provider_init(self):
        """OpenAI provider initializes with API key."""
        provider = OpenAIProvider(api_key="sk-test123")
        assert provider.api_key == "sk-test123"
        assert provider.provider_name == "OpenAI"
        assert provider.requires_api_key is True

    def test_gemini_provider_init(self):
        """Gemini provider initializes."""
        provider = GeminiProvider(api_key="test-key")
        assert provider.api_key == "test-key"
        assert provider.provider_name == "Gemini"

    def test_openrouter_provider_init(self):
        """OpenRouter provider initializes."""
        provider = OpenRouterProvider(api_key="sk-or-test")
        assert provider.provider_name == "OpenRouter"

    def test_get_text_provider_factory(self):
        """get_text_provider returns correct provider type."""
        provider = get_text_provider("openai", api_key="sk-test")
        assert isinstance(provider, OpenAIProvider)

        provider = get_text_provider("openrouter", api_key="sk-or-test")
        assert isinstance(provider, OpenRouterProvider)

    def test_unknown_text_provider(self):
        """Unknown provider raises ValueError."""
        with pytest.raises(ValueError, match="Unknown text provider"):
            get_text_provider("nonexistent")


class TestTextProviderMethods:
    """Test text provider methods."""

    def test_openai_default_model(self):
        """OpenAI has a default model."""
        provider = OpenAIProvider(api_key="sk-test")
        assert provider.get_default_model().startswith("gpt-")

    def test_gemini_default_model(self):
        """Gemini has a default model."""
        provider = GeminiProvider(api_key="test")
        model = provider.get_default_model()
        assert "gemini" in model.lower()

    def test_openai_cost_estimation(self):
        """OpenAI estimates costs."""
        provider = OpenAIProvider(api_key="sk-test")
        messages = [{"role": "user", "content": "test"}]
        cost = provider.estimate_cost(messages, "gpt-5.6-luna")
        assert isinstance(cost, float)
        assert cost >= 0

    def test_cloud_cost_estimates_do_not_assume_free_tier(self):
        """Account-specific free quotas are not assumed in cost estimates."""
        gemini = GeminiProvider(api_key="test")
        messages = [{"role": "user", "content": "test"}]
        assert gemini.estimate_cost(messages) > 0


class TestTextProviderValidation:
    """Test text provider input validation."""

    def test_invalid_model_rejection(self):
        """Invalid models are rejected."""
        provider = OpenAIProvider(api_key="sk-test")

        from living_storyworld.exceptions import InvalidModelError

        with pytest.raises(InvalidModelError):
            provider.generate(
                [{"role": "user", "content": "test"}], model="not-real-model-xyz"
            )


class TestTextProviderGeneration:
    """Test text generation with mocked SDK calls."""

    def test_openai_generate_success(self):
        """OpenAI provider generates text successfully."""
        provider = OpenAIProvider(api_key="sk-test")

        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Generated text"))]
        mock_response.usage = Mock(prompt_tokens=100, completion_tokens=50)

        with patch("openai.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = mock_response
            mock_openai.return_value = mock_client

            result = provider.generate([{"role": "user", "content": "test"}])

            assert isinstance(result, TextGenerationResult)
            assert result.content == "Generated text"
            assert result.provider == "openai"
            assert result.model == provider.get_default_model()
            assert result.estimated_cost >= 0

    def test_gemini_generate_success(self):
        """Gemini provider generates text."""
        provider = GeminiProvider(api_key="test-key")

        mock_response = Mock()
        mock_response.text = "Gemini generated text"
        mock_response.candidates = [Mock(finish_reason=FinishReason.STOP)]
        mock_response.usage_metadata = None
        with patch("google.genai.Client") as client:
            client.return_value.__enter__.return_value.models.generate_content.return_value = mock_response
            result = provider.generate([{"role": "system", "content": "A narrator"}, {"role": "user", "content": "test"}])
            options = client.return_value.__enter__.return_value.models.generate_content.call_args.kwargs
            assert options["config"].system_instruction == "A narrator"

            assert result.content == "Gemini generated text"
            assert result.provider == "gemini"
            assert result.cut_off is None

    def test_gemini_streams_and_enforces_a_schema(self):
        chunks = [Mock(text=piece, usage_metadata=None, candidates=None) for piece in ("A ", "story")]
        seen = []
        with patch("google.genai.Client") as client:
            models = client.return_value.__enter__.return_value.models
            models.generate_content_stream.return_value = chunks
            result = GeminiProvider(api_key="test-key").generate(
                [{"role": "user", "content": "test"}], schema={"type": "object"}, on_text=seen.append
            )
        assert result.content == "A story"
        assert seen == ["A ", "A story"]
        config = models.generate_content_stream.call_args.kwargs["config"]
        assert (config.response_mime_type, config.response_json_schema) == ("application/json", {"type": "object"})
        assert "closed the connection" in result.cut_off.message

    @pytest.mark.parametrize(
        "reason, why", [(FinishReason.MAX_TOKENS, "output limit"), (FinishReason.SAFETY, "rejected content")]
    )
    def test_gemini_says_why_a_reply_ended_early(self, reason, why):
        chunks = [Mock(text="A story", usage_metadata=None, candidates=[Mock(finish_reason=reason)])]
        with patch("google.genai.Client") as client:
            client.return_value.__enter__.return_value.models.generate_content_stream.return_value = chunks
            result = GeminiProvider(api_key="test-key").generate([{"role": "user", "content": "test"}], on_text=lambda text: None)
        assert result.content == "A story"
        assert why in result.cut_off.message


# ============================================================================
# Image Provider Core Tests
# ============================================================================


# ============================================================================
# Error Handling Tests
# ============================================================================


class TestProviderErrorHandling:
    """Test provider error handling."""

    def test_missing_api_key_error(self):
        """Providers raise error without API key."""
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises((ValueError, RuntimeError), match="API key"):
                OpenAIProvider()

            with pytest.raises((ValueError, RuntimeError), match="API"):
                OpenAIImageProvider()

    def test_api_error_handling(self):
        """Providers handle API errors."""
        provider = OpenAIProvider(api_key="sk-test")

        with patch("openai.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = Exception("API Error")
            mock_openai.return_value = mock_client

            with pytest.raises(Exception, match="API Error"):
                provider.generate([{"role": "user", "content": "test"}])


# ============================================================================
# Result Object Tests
# ============================================================================


class TestResultObjects:
    """Test result object creation."""

    def test_text_generation_result(self):
        """TextGenerationResult can be created."""
        result = TextGenerationResult(
            content="Generated text",
            provider="openai",
            model="gpt-4o-mini",
            estimated_cost=0.001,
        )
        assert result.content == "Generated text"
        assert result.provider == "openai"
        assert result.model == "gpt-4o-mini"
        assert result.estimated_cost == 0.001

    def test_image_generation_result(self):
        """ImageGenerationResult can be created."""
        result = ImageGenerationResult(
            image_path=Path("/tmp/image.png"),
            provider="openai",
            model="gpt-image-1-mini",
            estimated_cost=0.0,
        )
        assert result.image_path == Path("/tmp/image.png")
        assert result.provider == "openai"
        assert result.model == "gpt-image-1-mini"
        assert result.estimated_cost == 0.0
