"""Routes for correcting what the story remembers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncIterator, NamedTuple

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, Field

from ..corrections import Entry, Kind, NameTakenError, correct, forget, join
from ..image import delete_unused_portraits
from ..models import WorldState
from ..world import save_world
from .dependencies import get_validated_world_slug, load_world_async
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}", tags=["corrections"])

# The next chapter is told about each person and place in a line of their own.
OneLine = AfterValidator(lambda text: " ".join(text.split()))
Name = Annotated[str, Field(max_length=200), OneLine]
Line = Annotated[str, Field(max_length=2000), OneLine]


class PlaceCorrection(BaseModel):
    """Only the fields that are sent are changed."""

    name: Name = ""
    description: Line = ""


class PersonCorrection(PlaceCorrection):
    looks: Line = ""
    status: Line = Field("", description="Where they are and what is true for them after the last chapter they were in")


class Join(BaseModel):
    into: str = Field(description="The id of the one that keeps its details")


class SummaryCorrection(BaseModel):
    summary: str = Field(max_length=10_000)


class Page(NamedTuple):
    """What the reader had in front of them when they made the correction."""

    slug: str
    latest: int  # The number of the latest chapter, or 0
    version: int  # Its version


def _page(latest: int, version: int, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> Page:
    return Page(world_info[0], latest, version)


Shown = Annotated[Page, Depends(_page)]


@router.put("/characters/{entry_id:path}", status_code=204)
async def correct_person(entry_id: str, request: PersonCorrection, page: Shown) -> None:
    await _correct(page, "characters", entry_id, request)


@router.post("/characters/{entry_id:path}/join", status_code=204)
async def join_people(entry_id: str, request: Join, page: Shown) -> None:
    await _join(page, "characters", entry_id, request)


@router.delete("/characters/{entry_id:path}", status_code=204)
async def forget_person(entry_id: str, page: Shown) -> None:
    await _forget(page, "characters", entry_id)


@router.put("/locations/{entry_id:path}", status_code=204)
async def correct_place(entry_id: str, request: PlaceCorrection, page: Shown) -> None:
    await _correct(page, "locations", entry_id, request)


@router.post("/locations/{entry_id:path}/join", status_code=204)
async def join_places(entry_id: str, request: Join, page: Shown) -> None:
    await _join(page, "locations", entry_id, request)


@router.delete("/locations/{entry_id:path}", status_code=204)
async def forget_place(entry_id: str, page: Shown) -> None:
    await _forget(page, "locations", entry_id)


@router.put("/chapters/{chapter_num}/summary", status_code=204)
async def correct_summary(chapter_num: int, request: SummaryCorrection, page: Shown) -> None:
    """Change what later chapters are told about a chapter once it no longer fits in full."""
    summary = request.summary.strip()
    if not summary:
        raise HTTPException(status_code=400, detail="Write what happens in the chapter.")
    async with _changing(page) as state:
        chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
        if chapter is None:
            raise HTTPException(status_code=404, detail="Chapter not found")
        chapter.summary = summary


@asynccontextmanager
async def _changing(page: Page) -> AsyncIterator[WorldState]:
    """The people and places, which are saved afterwards."""
    with world_operation(page.slug):
        cfg, state, dirs = await load_world_async(page.slug)
        latest = state.chapters[-1] if state.chapters else None
        if (page.latest, page.version) != ((latest.number, latest.version) if latest else (0, 1)):
            raise HTTPException(
                status_code=409, detail="The story has changed since you opened it. Check your correction and save it again."
            )
        yield state
        await run_in_threadpool(save_world, page.slug, cfg, state, dirs)
        await run_in_threadpool(delete_unused_portraits, dirs["base"], state)


def _entry(state: WorldState, kind: Kind, entry_id: str) -> Entry:
    entry = getattr(state, kind).get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This isn't there anymore.")
    return entry


async def _correct(page: Page, kind: Kind, entry_id: str, request: PlaceCorrection) -> None:
    changes = request.model_dump(exclude_unset=True)
    if changes.get("name") == "":
        raise HTTPException(status_code=400, detail="Enter a name.")
    async with _changing(page) as state:
        _entry(state, kind, entry_id)
        try:
            correct(state, kind, entry_id, {field: value or None for field, value in changes.items()})
        except NameTakenError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


async def _join(page: Page, kind: Kind, entry_id: str, request: Join) -> None:
    async with _changing(page) as state:
        if _entry(state, kind, entry_id) is _entry(state, kind, request.into):
            raise HTTPException(status_code=400, detail="Choose another one to join it with.")
        join(state, kind, entry_id, request.into)


async def _forget(page: Page, kind: Kind, entry_id: str) -> None:
    async with _changing(page) as state:
        _entry(state, kind, entry_id)
        forget(state, kind, entry_id)
