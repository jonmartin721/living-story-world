from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from ..exceptions import LivingStoryworldError, describe_error
from ..image import NothingToDraw, redraw
from ..pictures import small_copy
from ..settings import load_user_settings
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}/images", tags=["images"])

# Thread pool for running sync operations
executor = ThreadPoolExecutor(max_workers=4)


class ImageGenerateRequest(BaseModel):
    chapter: Optional[int] = Field(None, ge=1, description="Chapter number")
    prompt: Optional[str] = Field(
        None, max_length=2000, description="Image generation prompt"
    )

    @field_validator("prompt")
    @classmethod
    def strip_whitespace(cls, v):
        return v.strip() if v else v


@router.post("")
async def generate_image(
    request: ImageGenerateRequest,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
):
    """Generate or regenerate a scene image"""
    with world_operation(world_info[0]):
        return await _generate_image(request, world_info)


@router.put("/{chapter_num}/previous")
async def use_previous_image(
    chapter_num: int, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> dict:
    """Swap a chapter's picture with the one it had before."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
        if chapter is None or not chapter.previous_scene:
            raise HTTPException(status_code=404, detail="This chapter has no earlier picture.")
        chapter.scene_filename, chapter.previous_scene = chapter.previous_scene, chapter.scene_filename
        chapter.image_model_used, chapter.previous_image_model = chapter.previous_image_model, chapter.image_model_used
        save_world(slug, cfg, state, dirs)
    return {"scene": f"/worlds/{slug}/media/scenes/{chapter.scene_filename}", "chapter": chapter_num}


@router.get("/small/{picture:path}", response_class=FileResponse)
def get_small_image(picture: str, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> FileResponse:
    """A small copy of a file in the world's media folder."""
    media = (world_info[1] / "media").resolve()
    path = (media / picture).resolve()
    if not path.is_relative_to(media) or path.suffix != ".png" or not path.is_file():
        raise HTTPException(status_code=404, detail="Picture not found")
    try:
        small = small_copy(world_info[1], path)
    except (OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(status_code=404, detail="Picture can't be opened") from exc
    return FileResponse(small, headers={"Cache-Control": "max-age=31536000, immutable"})


async def _generate_image(request: ImageGenerateRequest, world_info: tuple[str, Path]):
    slug, _ = world_info
    cfg, state, dirs = await load_world_async(slug)
    drawing = partial(redraw, slug, cfg, state, dirs, load_user_settings(), request.chapter, request.prompt)
    try:
        result = await asyncio.get_running_loop().run_in_executor(executor, drawing)
    except NothingToDraw as exc:
        raise HTTPException(status_code=400, detail=exc.explain()) from exc
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
    return {
        "scene": f"/worlds/{slug}/{result.image_path.relative_to(dirs['base']).as_posix()}",
        "chapter": request.chapter,
    }
