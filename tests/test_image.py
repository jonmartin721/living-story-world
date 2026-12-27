"""Tests for image generation functionality."""
import threading
from unittest.mock import MagicMock, patch

import pytest

from living_storyworld.config import STYLE_PACKS
from living_storyworld.exceptions import GenerationStopped, LivingStoryworldError
from living_storyworld.image import illustrate
from living_storyworld.models import WorldState
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.settings import UserSettings

SETTINGS = UserSettings(image_provider="horde")


@pytest.fixture
def provider():
    provider = MagicMock(takes_references=False)

    def generate(**options):
        options["output_path"].write_bytes(b"image")
        return ImageGenerationResult(options["output_path"], "horde", "community-model", 0.0)

    provider.generate.side_effect = generate
    with patch("living_storyworld.image.get_image_provider", return_value=provider):
        yield provider


@pytest.mark.parametrize("chapter, name", [(2, "scene-0002-*.png"), (None, "scene-*.png")])
def test_every_picture_is_a_new_file(tmp_path, provider, chapter, name):
    pictures = [illustrate(tmp_path, "flux-dev", "gouache", "A castle", WorldState(), SETTINGS, chapter) for _ in range(2)]
    first, second = (picture.image_path for picture in pictures)
    assert first != second
    assert all(file.read_bytes() == b"image" and file.match(name) for file in (first, second))
    assert provider.generate.call_args.kwargs["prompt"] == f"{STYLE_PACKS['gouache']} A castle"


def test_a_failed_picture_leaves_nothing_behind(tmp_path, provider):
    provider.generate.side_effect = RuntimeError("Provider failed")
    with pytest.raises(LivingStoryworldError, match="Provider failed"):
        illustrate(tmp_path, "flux-dev", "gouache", "A castle", WorldState(), SETTINGS, 1)
    provider.generate.assert_called_once()
    assert not (tmp_path / "media").exists()


@pytest.mark.parametrize("stopped, error", [(True, GenerationStopped), (False, FileNotFoundError)])
def test_an_image_does_not_bring_back_a_deleted_world(tmp_path, provider, stopped, error):
    """It can be stopped at any time, also when it was already checked."""
    stop = threading.Event()
    if stopped:
        stop.set()
    with pytest.raises(error):
        illustrate(tmp_path / "harbor", "flux-dev", "gouache", "A castle", WorldState(), SETTINGS, 1, stop=stop)
    assert not (tmp_path / "harbor").exists()
