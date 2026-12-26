from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..exceptions import LivingStoryworldError, describe_error
from ..generator import resolve_image_model
from ..image import illustrate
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


async def _generate_image(request: ImageGenerateRequest, world_info: tuple[str, Path]):
    slug, world_path = world_info
    cfg, state, dirs = await load_world_async(slug)

    # Determine prompt and chapter number
    prompt = request.prompt
    chapter_num = request.chapter

    if chapter_num is not None and not prompt:
        # Pull prompt from chapter record
        for ch in state.chapters:
            if ch.number == chapter_num:
                # Prefer concise image_prompt, fallback to scene_prompt for backward compatibility
                prompt = (
                    ch.image_prompt
                    if hasattr(ch, "image_prompt") and ch.image_prompt
                    else ch.scene_prompt
                )
                break

    if not prompt:
        raise HTTPException(
            status_code=400, detail="No prompt provided or found for chapter"
        )

    image_model = resolve_image_model(cfg, load_user_settings())

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            executor,
            partial(
                illustrate, dirs["base"], image_model, cfg.style_pack, prompt, state, chapter_num
            ),
        )
    except LivingStoryworldError as exc:
        # Portraits that were finished are kept even if the scene was not.
        save_world(slug, cfg, state, dirs)
        raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
    image_path = result.image_path
    scene_filename = image_path.relative_to(dirs["base"] / "media" / "scenes").as_posix()

    for ch in state.chapters:
        if ch.number == chapter_num:
            ch.generated_at = time.strftime("%Y-%m-%d %I:%M:%S %p")
            ch.image_model_used = result.model
            ch.scene_filename = scene_filename
    save_world(slug, cfg, state, dirs)

    return {
        "scene": f"/worlds/{slug}/media/scenes/{scene_filename}",
        "chapter": chapter_num,
    }
