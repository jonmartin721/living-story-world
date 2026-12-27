from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel

from ..exceptions import LivingStoryworldError, describe_error
from ..narration import Part, narration_dir, speak_part, split_chapter
from ..settings import load_user_settings
from .dependencies import get_validated_world_slug

router = APIRouter(prefix="/api/worlds/{slug}/narration/{filename}", tags=["narration"])

executor = ThreadPoolExecutor(max_workers=2)


class NarrationResponse(BaseModel):
    parts: list[Part]


class SpokenPartResponse(BaseModel):
    audio: str
    starts: Optional[list[float]]


# By file, because a rewritten chapter has another one, and its old text can still be on the page.
def read_parts(
    filename: str = PathParam(pattern=r"^[\w-]+\.md$"),
    world: tuple[str, Path] = Depends(get_validated_world_slug),
) -> list[Part]:
    try:
        return split_chapter((world[1] / "chapters" / filename).read_text("utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=404, detail="Chapter not found") from exc


@router.get("")
def get_narration(parts: list[Part] = Depends(read_parts)) -> NarrationResponse:
    """The chapter in the parts it is read aloud in."""
    return NarrationResponse(parts=parts)


# Not under the world's lock: listening to a chapter must not stop the next one from being written.
@router.post("/{index}")
async def speak(
    filename: str,
    index: int,
    parts: list[Part] = Depends(read_parts),
    world: tuple[str, Path] = Depends(get_validated_world_slug),
) -> SpokenPartResponse:
    """Read one part aloud, unless it was read before."""
    slug, base_dir = world
    if not 0 <= index < len(parts):
        raise HTTPException(status_code=404, detail="The chapter has changed. Start listening again.")
    run = partial(speak_part, base_dir, filename, parts, index, load_user_settings())
    try:
        spoken = await asyncio.get_running_loop().run_in_executor(executor, run)
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
    folder = narration_dir(base_dir, filename).relative_to(base_dir).as_posix()
    return SpokenPartResponse(audio=f"/worlds/{slug}/{folder}/{spoken.file}", starts=spoken.starts)
