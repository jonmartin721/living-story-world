from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..exceptions import LivingStoryworldError, describe_error
from ..narration import Part, narration_dir, speak_part, split_chapter
from ..settings import load_user_settings
from .dependencies import get_validated_world_slug, load_world_async

router = APIRouter(prefix="/api/worlds/{slug}/chapters/{chapter_num}/narration", tags=["narration"])

executor = ThreadPoolExecutor(max_workers=2)


class NarrationResponse(BaseModel):
    parts: list[Part]


class SpokenPartResponse(BaseModel):
    audio: str
    starts: Optional[list[float]]


async def read_parts(
    chapter_num: int, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> tuple[str, Path, list[Part]]:
    slug, _ = world_info
    _, state, dirs = await load_world_async(slug)
    chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
    path = dirs["base"] / "chapters" / chapter.filename if chapter else None
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="Chapter not found")
    return slug, dirs["base"], split_chapter(path.read_text("utf-8"))


@router.get("")
async def get_narration(chapter: tuple[str, Path, list[Part]] = Depends(read_parts)) -> NarrationResponse:
    """The chapter in the parts it is read aloud in."""
    return NarrationResponse(parts=chapter[2])


# Not under the world's lock: listening to a chapter must not stop the next one from being written.
@router.post("/{index}")
async def speak(
    chapter_num: int, index: int, chapter: tuple[str, Path, list[Part]] = Depends(read_parts)
) -> SpokenPartResponse:
    """Read one part aloud, unless it was read before."""
    slug, base_dir, parts = chapter
    if not 0 <= index < len(parts):
        raise HTTPException(status_code=404, detail="The chapter has changed. Start listening again.")
    run = partial(speak_part, base_dir, chapter_num, parts, index, load_user_settings())
    try:
        spoken = await asyncio.get_running_loop().run_in_executor(executor, run)
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
    folder = narration_dir(base_dir, chapter_num).relative_to(base_dir).as_posix()
    return SpokenPartResponse(audio=f"/worlds/{slug}/{folder}/{spoken.file}", starts=spoken.starts)
