"""A finished story to read before there is a model to write with."""

from __future__ import annotations

import shutil
from contextlib import suppress
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .palette import Palette, picture_palette
from .storage import new_world, read_json, set_current_world

SAMPLE = Path(__file__).parent / "sample"
SAMPLE_PICTURE = SAMPLE / "media" / "scenes" / "scene-0004-sample.webp"


@lru_cache(maxsize=1)
def sample_palette() -> Palette:
    pictures = []
    for scene in sorted((SAMPLE / "media" / "scenes").iterdir()):
        with Image.open(scene) as opened:
            pictures.append(opened.convert("RGB"))
    return picture_palette(pictures)


def add_sample() -> str:
    """Copy the story into the library, where it is a world like any other."""
    with new_world(read_json(SAMPLE / "config.json")["title"]) as (slug, folder):
        pictures = shutil.ignore_patterns("*.webp")
        shutil.copytree(SAMPLE, folder, ignore=pictures, copy_function=shutil.copyfile, dirs_exist_ok=True)
        # They are WebP to keep the download small. A world has PNG pictures.
        for picture in SAMPLE.rglob("*.webp"):
            with Image.open(picture) as opened:
                opened.save((folder / picture.relative_to(SAMPLE)).with_suffix(".png"), compress_level=1)
    with suppress(OSError):
        set_current_world(slug)
    return slug
