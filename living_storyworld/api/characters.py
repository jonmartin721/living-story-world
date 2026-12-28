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
from ..image import delete_unused_pictures, draw_portrait
from ..models import Character
from ..settings import load_user_settings
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .pages import Latest, Shown, refuse_changed, refuse_old_page
from .services import Painter, painter_of, refuse_other_services
from .world_operations import world_operation

# An id from an older world can be anything, also "mara/portrait", so nothing comes after it.
router = APIRouter(prefix="/api/worlds/{slug}/portraits", tags=["characters"])

executor = ThreadPoolExecutor(max_workers=2)


class PreviousPortraitRequest(BaseModel):
    shown: Shown = Shown()


class PortraitRequest(PreviousPortraitRequest):
    looks: Optional[str] = Field(None, max_length=2000, description="New looks, or none to keep them")
    services: Optional[Painter] = Field(None, description="What draws it. If Settings has another by now, nothing is sent")


@router.post("/{character_id:path}")
async def create_portrait(
    character_id: str,
    request: PortraitRequest,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
    latest: Latest = None,
) -> dict:
    """Draw a character's portrait, from new looks if there are any."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        refuse_old_page(state, latest)
        person = state.characters.get(character_id)
        if person is None:
            raise HTTPException(status_code=404, detail="Character not found")
        refuse_changed(person, request.shown)
        settings = load_user_settings()
        if settings.image_provider == "none":
            raise HTTPException(status_code=400, detail="Choose a service for pictures in Settings first.")
        refuse_other_services(painter_of(settings), request.services, "Settings changed since this page was opened.")
        looks, before = " ".join((request.looks or "").split()) or person.looks, person.looks
        if not looks:
            raise HTTPException(status_code=400, detail="Describe what they look like first.")
        in_thread = partial(asyncio.get_running_loop().run_in_executor, executor)
        model = resolve_image_model(cfg, settings)
        try:
            await in_thread(draw_portrait, dirs["base"], model, cfg.style_pack, person, settings, None, looks)
        except LivingStoryworldError as exc:
            raise HTTPException(status_code=502, detail=describe_error(exc, "")) from exc
        _keep_looks(person, before)
        await in_thread(save_world, slug, cfg, state, dirs)
        await in_thread(delete_unused_pictures, dirs["base"], state)
        return person.to_dict()


@router.put("/{character_id:path}")
async def use_previous_portrait(
    character_id: str,
    request: Optional[PreviousPortraitRequest] = None,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
    latest: Latest = None,
) -> dict:
    """Swap a portrait with the one before it."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        refuse_old_page(state, latest)
        person = state.characters.get(character_id)
        if person is None or not person.previous_portrait:
            raise HTTPException(status_code=404, detail="There is no earlier portrait.")
        if request:
            refuse_changed(person, request.shown)
        before = person.looks
        person.portrait, person.previous_portrait = person.previous_portrait, person.portrait
        if person.previous_looks:
            # The looks may have been corrected since it was drawn.
            person.looks, person.previous_looks = person.previous_looks, person.drawn_from or person.looks
            person.drawn_from = person.looks
        _keep_looks(person, before)
        save_world(slug, cfg, state, dirs)
        return person.to_dict()


def _keep_looks(person: Character, before: Optional[str]) -> None:
    """Looks that the reader has changed here are a correction too."""
    if person.looks != before and "looks" not in person.corrected:
        person.corrected.append("looks")
