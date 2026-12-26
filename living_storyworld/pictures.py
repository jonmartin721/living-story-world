"""Small copies of a world's pictures, and the colors the world takes from them."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import Image

from .cover import to_jpeg
from .generator import find_chapter_scene_path
from .models import WorldConfig, WorldState
from .palette import Palette, mood_palette, picture_palette
from .storage import write_bytes

logger = logging.getLogger(__name__)

SMALL = 640


def small_copy(base_dir: Path, picture: Path) -> Path:
    """The path of a small copy, which is made the first time. Pictures are never changed, only replaced."""
    small = base_dir / "media" / "small" / f"{picture.stem}.jpg"
    if not small.exists():
        with Image.open(picture) as opened:
            data = to_jpeg(opened, SMALL)
        write_bytes(small, data)
    return small


def delete_small_copies(base_dir: Path, pattern: str) -> None:
    for small in (base_dir / "media" / "small").glob(f"{pattern}.jpg"):
        small.unlink(missing_ok=True)


def scene_file(base_dir: Path, slug: str, chapter) -> Optional[Path]:
    address = find_chapter_scene_path(base_dir, slug, chapter)
    return base_dir / address.removeprefix(f"/worlds/{slug}/") if address else None


def world_palette(base_dir: Path, cfg: WorldConfig, state: WorldState) -> Palette:
    """Colors from the world's illustrations, or from its mood while there are none."""
    scenes = tuple(filter(None, (scene_file(base_dir, cfg.slug, chapter) for chapter in state.chapters)))
    return _palette_from(base_dir, scenes) or mood_palette(cfg.preset)


@lru_cache(maxsize=256)
def _palette_from(base_dir: Path, scenes: tuple[Path, ...]) -> Optional[Palette]:
    def read(scene: Path) -> Optional[Image.Image]:
        try:
            with Image.open(small_copy(base_dir, scene)) as small:
                return small.convert("RGB")
        # What Pillow does with a damaged file depends on where the damage is.
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            logger.warning("No colors from %s: %s", scene.name, exc)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        pictures = [picture for picture in pool.map(read, scenes) if picture]
    return picture_palette(pictures) if pictures else None
