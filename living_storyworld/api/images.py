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
from ..generator import find_chapter_scene_path
from ..image import NothingToDraw, redraw
from ..models import Chapter, WorldState
from ..pictures import small_copy
from ..settings import load_user_settings
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .pages import Latest, refuse_old_page, refuse_other
from .services import Painter, painter_of, refuse_other_services
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}/images", tags=["images"])

# Thread pool for running sync operations
executor = ThreadPoolExecutor(max_workers=4)


class PreviousImageRequest(BaseModel):
    shown: Optional[str] = Field(
        None, description="The chapter's picture on the page, empty for none. If it is another one by now, nothing changes"
    )


class ImageGenerateRequest(PreviousImageRequest):
    chapter: Optional[int] = Field(None, ge=1, description="Chapter number")
    prompt: Optional[str] = Field(
        None, max_length=2000, description="Image generation prompt"
    )
    services: Optional[Painter] = Field(None, description="What draws it. If Settings has another by now, nothing is sent")

    @field_validator("prompt")
    @classmethod
    def strip_whitespace(cls, v):
        return v.strip() if v else v


@router.post("")
async def generate_image(
    request: ImageGenerateRequest,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
    latest: Latest = None,
):
    """Generate or regenerate a scene image"""
    with world_operation(world_info[0]):
        return await _generate_image(request, world_info, latest)


@router.put("/{chapter_num}/previous")
async def use_previous_image(
    chapter_num: int,
    request: Optional[PreviousImageRequest] = None,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
    latest: Latest = None,
) -> dict:
    """Swap a chapter's picture with the one it had before."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        refuse_old_page(state, latest)
        chapter = _chapter(state, chapter_num)
        if chapter is None or not chapter.previous_scene:
            raise HTTPException(status_code=404, detail="This chapter has no earlier picture.")
        _refuse_other_picture(dirs["base"], slug, chapter, request)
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


def _chapter(state: WorldState, number: Optional[int]) -> Optional[Chapter]:
    return next((chapter for chapter in state.chapters if chapter.number == number), None)


def _refuse_other_picture(base_dir: Path, slug: str, chapter: Chapter, request: Optional[PreviousImageRequest]) -> None:
    if request and request.shown is not None:
        refuse_other(find_chapter_scene_path(base_dir, slug, chapter), request.shown)


async def _generate_image(request: ImageGenerateRequest, world_info: tuple[str, Path], latest: Optional[str]):
    slug, _ = world_info
    cfg, state, dirs = await load_world_async(slug)
    refuse_old_page(state, latest)
    if chapter := _chapter(state, request.chapter):
        _refuse_other_picture(dirs["base"], slug, chapter, request)
    settings = load_user_settings()
    refuse_other_services(painter_of(settings), request.services, "Settings changed since this page was opened.")
    drawing = partial(redraw, slug, cfg, state, dirs, settings, request.chapter, request.prompt)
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
