"""Routes for correcting what the story remembers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncIterator, NamedTuple, Optional, Union

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, Field

from ..corrections import Entry, Kind, NameTakenError, correct, forget, join
from ..image import delete_unused_pictures
from ..models import WorldState
from ..world import StoryChangedError, check_latest, save_world
from .dependencies import Latest, get_validated_world_slug, load_world_async
from .world_operations import world_operation

router = APIRouter(prefix="/api/worlds/{slug}", tags=["corrections"])

# The next chapter is told about each person and place in a line of their own.
OneLine = AfterValidator(lambda text: " ".join(text.split()))
Name = Annotated[str, Field(max_length=200), OneLine]
Line = Annotated[str, Field(max_length=2000), OneLine]


class Shown(BaseModel):
    """What the page has in some fields. If one is different by now, nothing changes."""

    name: Optional[str] = None
    description: Optional[str] = None
    looks: Optional[str] = None
    status: Optional[str] = None
    other_names: Optional[list[str]] = None  # Has more once another one was joined with it


class PlaceCorrection(BaseModel):
    """Only the fields that are sent are changed."""

    name: Name = ""
    description: Line = ""
    shown: Shown = Shown()


class PersonCorrection(PlaceCorrection):
    looks: Line = ""
    status: Line = Field("", description="Where they are and what is true for them after the last chapter they were in")


class JoinPlaces(BaseModel):
    into: str = Field(description="The id of the one that keeps its details")
    into_shown: Shown = Shown()
    changes: Optional[PlaceCorrection] = Field(None, description="Corrections to the other one before they are joined")


class JoinPeople(JoinPlaces):
    changes: Optional[PersonCorrection] = None


class SummaryCorrection(BaseModel):
    summary: str = Field(max_length=10_000)
    shown: Optional[str] = Field(None, description="The summary on the page. If it is different by now, nothing changes")


class Page(NamedTuple):
    slug: str
    latest: Optional[str]


def _page(latest: Latest = None, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> Page:
    return Page(world_info[0], latest)


OnPage = Annotated[Page, Depends(_page)]


@router.put("/characters/{entry_id:path}", status_code=204)
async def correct_person(entry_id: str, request: PersonCorrection, page: OnPage) -> None:
    await _correct(page, "characters", entry_id, request)


@router.post("/characters/{entry_id:path}/join", status_code=204)
async def join_people(entry_id: str, request: JoinPeople, page: OnPage) -> None:
    await _join(page, "characters", entry_id, request)


@router.delete("/characters/{entry_id:path}", status_code=204)
async def forget_person(entry_id: str, page: OnPage, shown: Optional[Shown] = None) -> None:
    await _forget(page, "characters", entry_id, shown)


@router.put("/locations/{entry_id:path}", status_code=204)
async def correct_place(entry_id: str, request: PlaceCorrection, page: OnPage) -> None:
    await _correct(page, "locations", entry_id, request)


@router.post("/locations/{entry_id:path}/join", status_code=204)
async def join_places(entry_id: str, request: JoinPlaces, page: OnPage) -> None:
    await _join(page, "locations", entry_id, request)


@router.delete("/locations/{entry_id:path}", status_code=204)
async def forget_place(entry_id: str, page: OnPage, shown: Optional[Shown] = None) -> None:
    await _forget(page, "locations", entry_id, shown)


@router.put("/chapters/{chapter_num}/summary", status_code=204)
async def correct_summary(chapter_num: int, request: SummaryCorrection, page: OnPage) -> None:
    """Change what later chapters are told about a chapter once it no longer fits in full."""
    summary = request.summary.strip()
    if not summary:
        raise HTTPException(status_code=400, detail="Write what happens in the chapter.")
    async with _changing(page) as state:
        chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
        if chapter is None:
            raise HTTPException(status_code=404, detail="Chapter not found")
        if request.shown is not None:
            _refuse_other(chapter.summary, request.shown)
        chapter.summary = summary


@asynccontextmanager
async def _changing(page: Page) -> AsyncIterator[WorldState]:
    """The people and places, which are saved afterwards."""
    with world_operation(page.slug):
        cfg, state, dirs = await load_world_async(page.slug)
        try:
            check_latest(state, page.latest)
        except StoryChangedError as exc:
            raise HTTPException(status_code=409, detail=exc.explain()) from exc
        try:
            yield state
        except NameTakenError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        await run_in_threadpool(save_world, page.slug, cfg, state, dirs)
        await run_in_threadpool(delete_unused_pictures, dirs["base"], state)


def _entry(state: WorldState, kind: Kind, entry_id: str) -> Entry:
    entry = getattr(state, kind).get(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This isn't there anymore.")
    return entry


def _refuse_other(now: Union[str, list[str], None], shown: Union[str, list[str], None]) -> None:
    if (now or None) != (shown or None):
        raise HTTPException(status_code=409, detail="This was changed somewhere else in the meantime. Take a look, then try again.")


def _refuse_changed(entry: Entry, shown: Shown) -> None:
    for field in shown.model_fields_set:
        _refuse_other(getattr(entry, field, None), getattr(shown, field))


async def _correct(page: Page, kind: Kind, entry_id: str, request: PlaceCorrection) -> None:
    async with _changing(page) as state:
        _change(state, kind, entry_id, request)


def _change(state: WorldState, kind: Kind, entry_id: str, request: PlaceCorrection) -> None:
    changes = request.model_dump(exclude_unset=True, exclude={"shown"})
    if changes.get("name") == "":
        raise HTTPException(status_code=400, detail="Enter a name.")
    _refuse_changed(_entry(state, kind, entry_id), request.shown)
    correct(state, kind, entry_id, {field: value or None for field, value in changes.items()})


async def _join(page: Page, kind: Kind, entry_id: str, request: JoinPlaces) -> None:
    async with _changing(page) as state:
        if _entry(state, kind, entry_id) is _entry(state, kind, request.into):
            raise HTTPException(status_code=400, detail="Choose another one to join it with.")
        _refuse_changed(_entry(state, kind, request.into), request.into_shown)
        if request.changes:
            _change(state, kind, entry_id, request.changes)
        join(state, kind, entry_id, request.into)


async def _forget(page: Page, kind: Kind, entry_id: str, shown: Optional[Shown]) -> None:
    async with _changing(page) as state:
        _refuse_changed(_entry(state, kind, entry_id), shown or Shown())
        forget(state, kind, entry_id)
