from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from ..exceptions import describe_error
from ..generator import find_chapter_scene_path, model_providers, serialize_chapter_response
from ..memory import people_of
from ..pictures import world_palette
from ..reading import load_reading, minutes, resume, save_reading, words_in
from ..settings import load_user_settings
from ..storage import (
    DELETED,
    WORLDS_DIR,
    delete_folder,
    forget_current_world,
    read_json,
    validate_slug,
    when_free,
    world_folders,
)
from ..world import init_world, load_world, save_config
from .chapters import active_jobs
from .dependencies import get_validated_world_slug
from .world_operations import active_world_operations, world_operation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/worlds", tags=["worlds"])


class WorldCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=200, description="World title")
    theme: str = Field(
        ..., min_length=1, max_length=1000, description="World theme/description"
    )
    style_pack: Optional[str] = Field(default=None, max_length=100)
    maturity_level: Optional[str] = Field(default=None, max_length=20)
    preset: Optional[str] = Field(default=None, max_length=50)
    enable_choices: bool = Field(default=True)
    slug: Optional[str] = Field(None, max_length=100)
    memory: Optional[str] = Field(
        None, max_length=10000, description="Persistent world memory"
    )
    authors_note: Optional[str] = Field(
        None, max_length=5000, description="Author's notes/instructions"
    )
    world_instructions: Optional[str] = Field(
        None, max_length=5000, description="World-specific instructions"
    )


class WorldUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    text_model: Optional[str] = Field(None, max_length=500)
    image_model: Optional[str] = Field(None, max_length=500)
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    theme: Optional[str] = Field(None, min_length=1, max_length=1000)
    style_pack: Optional[str] = Field(None, max_length=100)
    maturity_level: Optional[str] = Field(None, max_length=20)
    preset: Optional[str] = Field(None, max_length=50)
    enable_choices: Optional[bool] = Field(None)
    memory: Optional[str] = Field(None, max_length=10000)
    authors_note: Optional[str] = Field(None, max_length=5000)
    world_instructions: Optional[str] = Field(None, max_length=5000)


class Resume(BaseModel):
    chapter: int
    title: str
    minutes: int  # Left in that chapter


class WorldResponse(BaseModel):
    title: str
    slug: str
    theme: str
    style_pack: str
    text_model: str
    image_model: str
    maturity_level: str
    preset: str
    enable_choices: bool
    chapter_count: int
    cover: Optional[str] = None
    colors: dict
    last_read: Optional[str] = None
    resume: Optional[Resume] = None
    new_chapter: bool = False
    writing: bool = False
    memory: Optional[str] = None
    authors_note: Optional[str] = None
    world_instructions: Optional[str] = None


class DamagedWorldResponse(BaseModel):
    title: str
    folder: str
    problem: str = Field(..., description="Why it can't be opened")


def _summarize(slug: str) -> WorldResponse:
    cfg, state, dirs = load_world(slug)
    scenes = (find_chapter_scene_path(dirs["base"], slug, chapter) for chapter in reversed(state.chapters))
    reading = load_reading(dirs["base"])
    here = None
    if place := resume(dirs["base"], state):
        chapter = next(chapter for chapter in state.chapters if chapter.number == place[0])
        words = words_in(dirs["base"], chapter.filename)
        here = Resume(chapter=chapter.number, title=chapter.title, minutes=minutes(words * (1 - place[1])))
    return WorldResponse(
        **{name: value for name, value in cfg.to_dict().items() if name in WorldResponse.model_fields},
        chapter_count=len(state.chapters),
        cover=next(filter(None, scenes), None),
        colors=world_palette(dirs["base"], cfg, state).to_dict(),
        last_read=reading.at if reading else None,
        resume=here,
        new_chapter=bool(reading and state.chapters and state.chapters[-1].number > reading.latest),
        writing=active_world_operations.get(slug) in active_jobs,
    )


def _explain(folder: Path, reason: Exception) -> DamagedWorldResponse:
    config = read_json(folder / "config.json")
    title = config.get("title") if isinstance(config, dict) else None
    try:
        validate_slug(folder.name)
        if isinstance(reason, ValidationError):
            wrong = " and ".join(str(error["loc"][0]) for error in reason.errors())
            problem = f"Its config.json has a wrong value for {wrong}."
        else:
            problem = describe_error(reason, "Something went wrong. The log has the details.")
    except ValueError:
        problem = "Its folder's name can only have lowercase letters, numbers and hyphens."
    return DamagedWorldResponse(
        title=title if isinstance(title, str) and title else folder.name, folder=str(folder), problem=problem
    )


def _summarize_all() -> list[WorldResponse | DamagedWorldResponse]:
    worlds, damaged = [], []
    for folder in world_folders():
        try:
            worlds.append(_summarize(folder.name))
        except Exception as exc:
            logger.warning("%s can't be opened", folder, exc_info=True)
            damaged.append(_explain(folder, exc))
    # The world read last comes first.
    worlds.sort(key=lambda world: (world.last_read or "", world.title), reverse=True)
    return [*worlds, *damaged]


@router.get("", response_model=List[WorldResponse | DamagedWorldResponse])
async def list_worlds():
    """List all worlds, the ones that can't be opened last"""
    return await run_in_threadpool(_summarize_all)


def check_room() -> None:
    """Refuse another world when there are too many or the disk is almost full."""
    existing_worlds = len(world_folders())
    max_worlds = int(os.environ.get("MAX_WORLDS_PER_INSTANCE", "100"))

    if existing_worlds >= max_worlds:
        raise HTTPException(
            status_code=429,
            detail=f"Maximum number of worlds ({max_worlds}) reached. Delete some worlds before creating new ones.",
        )

    try:
        stat = shutil.disk_usage(
            WORLDS_DIR.parent if WORLDS_DIR.exists() else Path.home()
        )
        min_free_mb = 100
        free_mb = stat.free / (1024 * 1024)
        if free_mb < min_free_mb:
            raise HTTPException(
                status_code=507,
                detail=f"Insufficient disk space ({free_mb:.0f}MB free, need {min_free_mb}MB minimum)",
            )
    except OSError as e:
        # Log but don't block on disk check failure
        logger.warning(f"Failed to check disk space: {e}")


@router.post("", response_model=WorldResponse)
async def create_world(request: WorldCreateRequest):
    """Create a new world"""
    check_room()
    try:
        slug = init_world(
            title=request.title,
            theme=request.theme,
            style_pack=request.style_pack,
            slug=request.slug,
            maturity_level=request.maturity_level,
            preset=request.preset,
            enable_choices=request.enable_choices,
            memory=request.memory,
            authors_note=request.authors_note,
            world_instructions=request.world_instructions,
        )
    except FileExistsError:
        raise HTTPException(
            status_code=409,
            detail="A world with that name already exists. Choose another name.",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return _summarize(slug)


@router.get("/{slug}", response_model=dict)
async def get_world(world_info: tuple[str, Path] = Depends(get_validated_world_slug)):
    """Get detailed world information including chapters"""
    return await run_in_threadpool(_describe, world_info[0])


def _describe(slug: str) -> dict:
    cfg, state, dirs = load_world(slug)
    place = resume(dirs["base"], state)
    chapters = [
        {
            **serialize_chapter_response(slug, chapter, scene=find_chapter_scene_path(dirs["base"], slug, chapter)),
            "characters_in_scene": [person.name for person in people_of(chapter, state)],
            "words": words_in(dirs["base"], chapter.filename),
        }
        for chapter in state.chapters
    ]

    return {
        "config": {
            "title": cfg.title,
            "slug": cfg.slug,
            "theme": cfg.theme,
            "style_pack": cfg.style_pack,
            "text_model": cfg.text_model,
            "image_model": cfg.image_model,
            "text_model_providers": model_providers(cfg, "text"),
            "image_model_providers": model_providers(cfg, "image"),
            "maturity_level": getattr(cfg, "maturity_level", "general"),
            "preset": getattr(cfg, "preset", "cozy-adventure"),
            "enable_choices": getattr(cfg, "enable_choices", False),
            "memory": getattr(cfg, "memory", None),
            "authors_note": getattr(cfg, "authors_note", None),
            "world_instructions": getattr(cfg, "world_instructions", None),
        },
        "state": {
            "next_chapter": state.next_chapter,
            "characters": {
                key: character.to_dict() for key, character in state.characters.items()
            },
            "locations": {
                key: location.to_dict() for key, location in state.locations.items()
            },
        },
        "chapters": chapters,
        "colors": world_palette(dirs["base"], cfg, state).to_dict(),
        "reading": {"chapter": place[0], "place": place[1]} if place else None,
    }


class ReadingRequest(BaseModel):
    chapter: int = Field(..., ge=0, description="0 before the first chapter")
    place: float = Field(0, ge=0, le=1, description="How much of the chapter is read")


@router.put("/{slug}/reading", status_code=204)
def set_reading(request: ReadingRequest, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> None:
    """Remember where the reader is."""
    _, state, dirs = load_world(world_info[0])
    save_reading(dirs["base"], state, request.chapter, request.place)


@router.put("/{slug}")
async def update_world(
    request: WorldUpdateRequest,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
):
    """Update world configuration"""
    slug, _ = world_info
    with world_operation(slug):
        return await run_in_threadpool(_update, slug, request)


def _update(slug: str, request: WorldUpdateRequest) -> dict:
    cfg, _, dirs = load_world(slug)

    settings = load_user_settings()
    for kind in ("text", "image"):
        model = getattr(request, f"{kind}_model")
        if model is not None and model.strip() != getattr(cfg, f"{kind}_model"):
            setattr(cfg, f"{kind}_model", model.strip())
            provider = getattr(settings, f"{kind}_provider") if model.strip() else ""
            setattr(cfg, f"{kind}_provider", "" if provider == "none" else provider)
    if request.title is not None:
        cfg.title = request.title
    if request.theme is not None:
        cfg.theme = request.theme
    if request.style_pack is not None:
        cfg.style_pack = request.style_pack
    if request.maturity_level is not None:
        cfg.maturity_level = request.maturity_level
    if request.preset is not None:
        cfg.preset = request.preset
    if request.enable_choices is not None:
        cfg.enable_choices = request.enable_choices
    if request.memory is not None:
        cfg.memory = request.memory
    if request.authors_note is not None:
        cfg.authors_note = request.authors_note
    if request.world_instructions is not None:
        cfg.world_instructions = request.world_instructions

    save_config(cfg, dirs)

    return {
        "message": "World updated",
        "config": {
            "title": cfg.title,
            "slug": cfg.slug,
            "theme": cfg.theme,
            "style_pack": cfg.style_pack,
            "text_model": cfg.text_model,
            "image_model": cfg.image_model,
            "maturity_level": getattr(cfg, "maturity_level", "general"),
            "preset": getattr(cfg, "preset", "cozy-adventure"),
            "enable_choices": getattr(cfg, "enable_choices", False),
            "memory": cfg.memory,
            "authors_note": cfg.authors_note,
            "world_instructions": cfg.world_instructions,
        },
    }


@router.delete("/{slug}")
async def delete_world(
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
):
    """Delete a world"""
    slug, world_path = world_info
    with world_operation(slug):
        # Moved away first, so that a file in use can't leave half a world behind.
        deleted = world_path.with_name(f"{DELETED}{uuid4().hex}")
        try:
            await run_in_threadpool(when_free, lambda: world_path.rename(deleted))
        except PermissionError as exc:
            detail = "Another program has a file of this world open. Close it there, then try again."
            raise HTTPException(status_code=409, detail=detail) from exc
        await run_in_threadpool(delete_folder, deleted)
        forget_current_world(slug)
    return {"message": f"World {slug} deleted"}
