"""Tests for image generation functionality."""
import json
import threading
from unittest.mock import MagicMock, patch

import pytest

from living_storyworld.config import STYLE_PACKS
from living_storyworld.exceptions import GenerationStopped, LivingStoryworldError
from living_storyworld.image import _append_media_index, illustrate
from living_storyworld.models import WorldState
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.settings import UserSettings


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


@pytest.fixture
def provider():
    provider = MagicMock(takes_references=False)

    def generate(**options):
        options["output_path"].write_bytes(b"image")
        return ImageGenerationResult(options["output_path"], "horde", "community-model", 0.0)

    provider.generate.side_effect = generate
    with (
        patch("living_storyworld.image.load_user_settings", return_value=UserSettings(image_provider="horde")),
        patch("living_storyworld.image.get_image_provider", return_value=provider),
    ):
        yield provider


@pytest.mark.parametrize("chapter, name", [(2, "scene-0002-*.png"), (None, "scene-*.png")])
def test_every_picture_is_a_new_file_with_its_origin_on_record(tmp_path, provider, chapter, name):
    pictures = [illustrate(tmp_path, "flux-dev", "gouache", "A castle", WorldState(), chapter) for _ in range(2)]
    records = json.loads((tmp_path / "media/index.json").read_text())
    files = [tmp_path / record["file"] for record in records]
    assert files == [picture.image_path for picture in pictures] and files[0] != files[1]
    assert all(file.read_bytes() == b"image" and file.match(name) for file in files)
    assert (records[0]["provider"], records[0]["model"]) == ("horde", "community-model")
    assert provider.generate.call_args.kwargs["prompt"] == f"{STYLE_PACKS['gouache']} A castle"


def test_a_failed_picture_leaves_nothing_behind(tmp_path, provider):
    provider.generate.side_effect = RuntimeError("Provider failed")
    with pytest.raises(LivingStoryworldError, match="Provider failed"):
        illustrate(tmp_path, "flux-dev", "gouache", "A castle", WorldState(), 1)
    provider.generate.assert_called_once()
    assert not (tmp_path / "media").exists()


def test_skipped_image_does_not_bring_back_a_deleted_world(tmp_path, provider):
    stop = threading.Event()
    stop.set()
    with pytest.raises(GenerationStopped):
        illustrate(tmp_path / "harbor", "flux-dev", "gouache", "A castle", WorldState(), 1, stop=stop)
    assert not (tmp_path / "harbor").exists()
