from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..exceptions import LivingStoryworldError, describe_error
from ..generator import resolve_image_model
from ..image import delete_unused_portraits, draw_portrait
from ..settings import load_user_settings
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}/characters", tags=["characters"])

executor = ThreadPoolExecutor(max_workers=2)


class PortraitRequest(BaseModel):
    looks: Optional[str] = Field(None, max_length=2000, description="New looks, or none to keep them")


@router.post("/{character_id:path}/portrait")
async def create_portrait(
    character_id: str, request: PortraitRequest, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> dict:
    """Draw a character's portrait, from new looks if there are any."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        person = state.characters.get(character_id)
        if person is None:
            raise HTTPException(status_code=404, detail="Character not found")
        settings = load_user_settings()
        if settings.image_provider == "none":
            raise HTTPException(status_code=400, detail="Choose a service for pictures in Settings first.")
        before = person.looks
        person.looks = (request.looks or "").strip() or before
        if not person.looks:
            raise HTTPException(status_code=400, detail="Describe what they look like first.")
        in_thread = partial(asyncio.get_running_loop().run_in_executor, executor)
        model = resolve_image_model(cfg, settings)
        try:
            await in_thread(draw_portrait, dirs["base"], model, cfg.style_pack, person, settings)
        except LivingStoryworldError as exc:
            raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
        person.previous_looks = before if person.previous_portrait else None
        await in_thread(save_world, slug, cfg, state, dirs)
        await in_thread(delete_unused_portraits, dirs["base"], state)
        return person.to_dict()


@router.put("/{character_id:path}/portrait/previous")
async def use_previous_portrait(
    character_id: str, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> dict:
    """Swap a portrait with the one before it."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        person = state.characters.get(character_id)
        if person is None or not person.previous_portrait:
            raise HTTPException(status_code=404, detail="There is no earlier portrait.")
        person.portrait, person.previous_portrait = person.previous_portrait, person.portrait
        if person.previous_looks:
            person.looks, person.previous_looks = person.previous_looks, person.looks
        save_world(slug, cfg, state, dirs)
        return person.to_dict()
