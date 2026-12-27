"""A finished story to read before there is a model to write with."""

from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from PIL import Image

from .palette import Palette, picture_palette
from .storage import COPYING, WORLDS_DIR, delete_folder, free_slug, read_json, set_current_world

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
    copy = WORLDS_DIR / f"{COPYING}{uuid4().hex}"
    try:
        shutil.copytree(SAMPLE, copy, ignore=shutil.ignore_patterns("*.webp"), copy_function=shutil.copyfile)
        # They are WebP to keep the download small. A world has PNG pictures.
        for picture in SAMPLE.rglob("*.webp"):
            with Image.open(picture) as opened:
                opened.save((copy / picture.relative_to(SAMPLE)).with_suffix(".png"), compress_level=1)
        slug = free_slug(read_json(SAMPLE / "config.json")["title"])
        copy.rename(WORLDS_DIR / slug)
    except OSError:
        delete_folder(copy)
        raise
    set_current_world(slug)
    return slug
