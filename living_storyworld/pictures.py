"""Small copies of a world's pictures, and the colors the world takes from them."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image

from .cover import to_jpeg
from .generator import find_chapter_scene_path
from .models import WorldConfig, WorldState
from .palette import Palette, mood_palette, picture_palette
from .storage import delete_file, write_bytes

logger = logging.getLogger(__name__)

SMALL = 640
# Paper is at least this bright, from 0 to 255.
PAPER = 210

# The colors of each world, with the pictures they were taken from
_palettes: dict[Path, tuple[list[Path], Palette]] = {}
_saving = threading.Lock()


def trim_paper(picture: Path) -> None:
    """Cut off the blank paper that some art styles leave around a picture."""
    with Image.open(picture) as opened:
        image = opened.convert("RGB")
    gray = image.convert("L")
    width, height = gray.size
    sides = ((0, 0, width, 1), (0, height - 1, width, height), (0, 0, 1, height), (width - 1, 0, width, height))
    border = sorted(b"".join(gray.crop(side).tobytes() for side in sides))
    paper = border[len(border) // 2]
    if paper < PAPER:
        return
    blank = gray.point([255 if abs(level - paper) < 20 else 0 for level in range(256)])

    def margin(line: bytes) -> int:
        """Up to where more than half of each row or column is blank."""
        return next((index for index, share in enumerate(line) if share < 128), len(line))

    columns = blank.resize((width, 1), Image.Resampling.BOX).tobytes()
    rows = blank.resize((1, height), Image.Resampling.BOX).tobytes()
    left, right, top, bottom = margin(columns), margin(columns[::-1]), margin(rows), margin(rows[::-1])
    # A bright sky only touches some of the sides, and snow goes on for longer than paper does.
    if min(left, right, top, bottom) > 0 and max(left, right) * 8 <= width and max(top, bottom) * 8 <= height:
        data = BytesIO()
        image.crop((left, top, width - right, height - bottom)).save(data, "PNG")
        write_bytes(picture, data.getvalue())


def small_copy(base_dir: Path, picture: Path) -> Path:
    """The path of a small copy, which is made the first time. Pictures are never changed, only replaced."""
    small = base_dir / "media" / "small" / f"{picture.stem}.jpg"
    if not small.exists():
        with Image.open(picture) as opened:
            data = to_jpeg(opened, SMALL)
        # Not its parents: the world may have been deleted meanwhile.
        small.parent.mkdir(exist_ok=True)
        # Two pages can ask for it at once, and on Windows it can't be read while it's replaced.
        with _saving:
            if not small.exists():
                write_bytes(small, data)
    return small


def delete_small_copies(base_dir: Path, pattern: str) -> None:
    for small in (base_dir / "media" / "small").glob(f"{pattern}.jpg"):
        delete_file(small)


def scene_file(base_dir: Path, slug: str, chapter) -> Optional[Path]:
    address = find_chapter_scene_path(base_dir, slug, chapter)
    return base_dir / address.removeprefix(f"/worlds/{slug}/") if address else None


def world_palette(base_dir: Path, cfg: WorldConfig, state: WorldState) -> Palette:
    """Colors from the world's illustrations, or from its mood while there are none."""
    scenes = [scene for chapter in state.chapters if (scene := scene_file(base_dir, cfg.slug, chapter))]
    if base_dir in _palettes and _palettes[base_dir][0] == scenes:
        return _palettes[base_dir][1]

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
    if not pictures:
        return mood_palette(cfg.preset)
    palette = picture_palette(pictures)
    # A picture that can't be read now may be fine the next time.
    if len(pictures) == len(scenes):
        _palettes[base_dir] = scenes, palette
    return palette
