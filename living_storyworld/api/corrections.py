"""Routes for correcting what the story remembers."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, Field

from ..corrections import Kind, NameTakenError, correct, forget
from ..image import delete_unused_portraits
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}", tags=["corrections"])

# The next chapter is told about each person and place in a line of their own.
Line = Annotated[str, Field(max_length=2000), AfterValidator(lambda text: " ".join(text.split()))]


class PlaceCorrection(BaseModel):
    """Only the fields that are sent are changed."""

    name: Line = Field("", max_length=200)
    description: Line = ""
    join: bool = Field(False, description="Join it with the one that already has the new name")


class PersonCorrection(PlaceCorrection):
    looks: Line = ""
    status: Line = Field("", description="Where they are and what is true for them after the last chapter they were in")


class SummaryCorrection(BaseModel):
    summary: str = Field(max_length=10_000)


@router.put("/characters/{entry_id:path}", status_code=204)
async def correct_person(
    entry_id: str, request: PersonCorrection, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> None:
    await _change(world_info[0], "characters", entry_id, request)


@router.delete("/characters/{entry_id:path}", status_code=204)
async def forget_person(entry_id: str, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> None:
    await _change(world_info[0], "characters", entry_id)


@router.put("/locations/{entry_id:path}", status_code=204)
async def correct_place(
    entry_id: str, request: PlaceCorrection, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> None:
    await _change(world_info[0], "locations", entry_id, request)


@router.delete("/locations/{entry_id:path}", status_code=204)
async def forget_place(entry_id: str, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> None:
    await _change(world_info[0], "locations", entry_id)


async def _change(slug: str, kind: Kind, entry_id: str, request: Optional[PlaceCorrection] = None) -> None:
    """Correct a person or place, or forget them if there is no request."""
    changes = request.model_dump(exclude_unset=True, exclude={"join"}) if request else {}
    if changes.get("name") == "":
        raise HTTPException(status_code=400, detail="Enter a name.")
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        if entry_id not in getattr(state, kind):
            raise HTTPException(status_code=404, detail="This isn't there anymore. Reload the page.")
        try:
            if request:
                correct(state, kind, entry_id, {field: value or None for field, value in changes.items()}, request.join)
            else:
                forget(state, kind, entry_id)
        except NameTakenError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        await run_in_threadpool(save_world, slug, cfg, state, dirs)
        await run_in_threadpool(delete_unused_portraits, dirs["base"], state)


@router.put("/chapters/{chapter_num}/summary", status_code=204)
async def correct_summary(
    chapter_num: int, request: SummaryCorrection, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> None:
    """Change what later chapters are told about a chapter once it no longer fits in full."""
    slug, _ = world_info
    summary = request.summary.strip()
    if not summary:
        raise HTTPException(status_code=400, detail="Write what happens in the chapter.")
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
        if chapter is None:
            raise HTTPException(status_code=404, detail="Chapter not found")
        chapter.summary = summary
        await run_in_threadpool(save_world, slug, cfg, state, dirs)
