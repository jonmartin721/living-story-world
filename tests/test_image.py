"""Tests for image generation functionality."""
import json
from unittest.mock import MagicMock, patch

import pytest

from living_storyworld.exceptions import LivingStoryworldError
from living_storyworld.image import (
    _append_media_index,
    _cache_key,
    generate_scene_image,
)


class TestCacheKey:
    """Test cache key generation."""

    def test_same_inputs_same_key(self):
        """Test same inputs produce same cache key."""
        key1 = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")
        key2 = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")

        assert key1 == key2

    def test_different_prompts_different_keys(self):
        """Test different prompts produce different keys."""
        key1 = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")
        key2 = _cache_key("scene", "storybook-ink", "A desert", "16:9", "flux-dev")

        assert key1 != key2

    def test_different_styles_different_keys(self):
        """Test different styles produce different keys."""
        key1 = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")
        key2 = _cache_key("scene", "pixel-rpg", "A forest", "16:9", "flux-dev")

        assert key1 != key2

    def test_different_aspect_ratios_different_keys(self):
        """Test different aspect ratios produce different keys."""
        key1 = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")
        key2 = _cache_key("scene", "storybook-ink", "A forest", "1:1", "flux-dev")

        assert key1 != key2

    def test_key_is_hex_string(self):
        """Test cache key is hexadecimal string."""
        key = _cache_key("scene", "storybook-ink", "A forest", "16:9", "flux-dev")

        assert isinstance(key, str)
        assert len(key) == 16
        assert all(c in "0123456789abcdef" for c in key)


class TestGenerateSceneImage:
    """Test scene image generation."""

    def test_uses_cached_image(self, tmp_path):
        """Test that existing cached image is reused."""
        scenes_dir = tmp_path / "media" / "scenes"
        scenes_dir.mkdir(parents=True)

        # Create a "cached" image
        cached_file = scenes_dir / "scene-0001-abcd1234.png"
        cached_file.write_bytes(b"cached image")

        with patch("living_storyworld.image._cache_key") as mock_cache_key, \
             patch("living_storyworld.image.load_user_settings") as mock_settings:
            mock_cache_key.return_value = "abcd1234"
            mock_settings.return_value = MagicMock(image_provider="openai")

            result = generate_scene_image(
                tmp_path,
                "flux",
                "storybook-ink",
                "A forest scene",
                chapter_num=1,
            )

            # Should return cached file without calling provider
            assert result == cached_file
            assert result.read_bytes() == b"cached image"

    def test_generates_new_image(self, tmp_path):
        """Test generating new image when cache miss."""
        scenes_dir = tmp_path / "media" / "scenes"
        scenes_dir.mkdir(parents=True)
        (tmp_path / "media").mkdir(exist_ok=True)

        mock_provider = MagicMock()
        mock_result = MagicMock()
        mock_result.provider = "openai"
        mock_result.model = "flux"
        mock_result.estimated_cost = 0.0

        with patch("living_storyworld.image._cache_key") as mock_cache_key, \
             patch("living_storyworld.image.load_user_settings") as mock_settings, \
             patch("living_storyworld.image.get_image_provider") as mock_get_provider, \
             patch("living_storyworld.image._append_media_index") as mock_append:
            mock_provider.generate.side_effect = lambda **options: (
                options["output_path"].write_bytes(b"new") and mock_result
            )
            mock_cache_key.return_value = "newkey123"
            mock_settings.return_value = MagicMock(image_provider="openai")
            mock_get_provider.return_value = mock_provider

            result = generate_scene_image(
                tmp_path,
                "flux",
                "storybook-ink",
                "A castle",
                chapter_num=2,
            )
            assert result == scenes_dir / "scene-0002-newkey123.png"
            assert result.read_bytes() == b"new"

            # Should generate new image
            mock_provider.generate.assert_called_once()
            mock_append.assert_called_once()

            # Verify prompt includes style
            call_args = mock_provider.generate.call_args
            assert "storybook-ink" in call_args[1]["prompt"] or "storybook" in str(call_args)

    def test_bypass_cache(self, tmp_path):
        """Test bypassing cache with bypass_cache=True."""
        scenes_dir = tmp_path / "media" / "scenes"
        scenes_dir.mkdir(parents=True)
        (tmp_path / "media").mkdir(exist_ok=True)

        # Create cached image
        cached_file = scenes_dir / "scene-0001-testkey.png"
        cached_file.write_bytes(b"old")

        mock_provider = MagicMock()
        mock_result = MagicMock()
        mock_result.provider = "openai"
        mock_result.model = "flux"
        mock_result.estimated_cost = 0.0
        mock_provider.generate.side_effect = lambda **options: (
            options["output_path"].write_bytes(b"new") and mock_result
        )

        with patch("living_storyworld.image._cache_key") as mock_cache_key, \
             patch("living_storyworld.image.load_user_settings") as mock_settings, \
             patch("living_storyworld.image.get_image_provider") as mock_get_provider, \
             patch("living_storyworld.image._append_media_index"):
            mock_cache_key.return_value = "testkey"
            mock_settings.return_value = MagicMock(image_provider="openai")
            mock_get_provider.return_value = mock_provider

            result = generate_scene_image(
                tmp_path,
                "flux",
                "storybook-ink",
                "A scene",
                chapter_num=1,
                bypass_cache=True,
            )

            # Should generate new image despite cached version existing
            mock_provider.generate.assert_called_once()

            # Result should have timestamp suffix, not be the cached file
            assert result != cached_file

    def test_image_failure_does_not_contact_another_paid_service(self, tmp_path):
        provider = MagicMock()
        provider.generate.side_effect = RuntimeError("Provider failed")
        with patch("living_storyworld.image.load_user_settings", return_value=MagicMock(image_provider="openai")), patch("living_storyworld.image.get_image_provider", return_value=provider) as factory:
            with pytest.raises(LivingStoryworldError, match="Provider failed"):
                generate_scene_image(tmp_path, "flux-dev", "storybook-ink", "A scene", chapter_num=1)
        factory.assert_called_once()
        assert not (tmp_path / "media/index.json").exists()


class TestAppendMediaIndex:
    """Test media index management."""

    def test_create_new_index(self, tmp_path):
        """Test creating new media index."""
        entry = {
            "type": "scene",
            "chapter": 1,
            "file": "media/scenes/scene-0001.png",
        }

        _append_media_index(tmp_path, entry)

        index_file = tmp_path / "media" / "index.json"
        assert index_file.exists()

        data = json.loads(index_file.read_text())
        assert len(data) == 1
        assert data[0]["type"] == "scene"
        assert data[0]["chapter"] == 1

    def test_append_to_existing_index(self, tmp_path):
        """Test appending to existing index."""
        index_file = tmp_path / "media" / "index.json"
        index_file.parent.mkdir(parents=True)

        # Create existing index
        existing = [{"type": "scene", "chapter": 1}]
        index_file.write_text(json.dumps(existing))

        # Append new entry
        new_entry = {"type": "scene", "chapter": 2}
        _append_media_index(tmp_path, new_entry)

        data = json.loads(index_file.read_text())
        assert len(data) == 2
        assert data[0]["chapter"] == 1
        assert data[1]["chapter"] == 2

    def test_handle_corrupted_index(self, tmp_path):
        """Test handling corrupted index file."""
        index_file = tmp_path / "media" / "index.json"
        index_file.parent.mkdir(parents=True)

        # Create corrupted index
        index_file.write_text("{invalid json")

        # Should handle gracefully and create new index
        entry = {"type": "scene", "chapter": 1}
        _append_media_index(tmp_path, entry)

        data = json.loads(index_file.read_text())
        assert len(data) == 1
        assert data[0]["chapter"] == 1


def test_provider_identity_survives_media_index_and_cache(tmp_path):
    from living_storyworld.image import generate_scene_result
    from living_storyworld.providers.image import ImageGenerationResult
    from living_storyworld.settings import UserSettings

    fallback = MagicMock()

    def generate(**kwargs):
        path = kwargs["output_path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")
        return ImageGenerationResult(path, "horde", "community-model", 0.0)

    fallback.generate.side_effect = generate
    with (
        patch("living_storyworld.image.load_user_settings", return_value=UserSettings(image_provider="horde")),
        patch("living_storyworld.image.get_image_provider", return_value=fallback),
    ):
        result = generate_scene_result(tmp_path, "flux-dev", "storybook-ink", "Harbor", 1)
        cached = generate_scene_result(tmp_path, "flux-dev", "storybook-ink", "Harbor", 1)
    record = json.loads((tmp_path / "media/index.json").read_text())[0]
    assert (result.provider, result.model) == ("horde", "community-model")
    assert (record["provider"], record["model"]) == ("horde", "community-model")
    assert (cached.provider, cached.model, cached.cached) == ("horde", "community-model", True)
    fallback.generate.assert_called_once()


def test_skipped_image_does_not_bring_back_a_deleted_world(tmp_path):
    import threading

    from living_storyworld.exceptions import GenerationStopped
    from living_storyworld.image import generate_scene_result
    from living_storyworld.settings import UserSettings

    base, stop = tmp_path / "harbor", threading.Event()
    provider = MagicMock()

    def generate(**options):
        options["output_path"].write_bytes(b"image")
        stop.set()
        return MagicMock()

    provider.generate.side_effect = generate
    with (
        patch("living_storyworld.image.load_user_settings", return_value=UserSettings(image_provider="comfyui")),
        patch("living_storyworld.image.get_image_provider", return_value=provider),
        pytest.raises(GenerationStopped),
    ):
        generate_scene_result(base, "workflow", "storybook-ink", "Harbor", 1, revision=True, stop=stop)
    assert not base.exists()
