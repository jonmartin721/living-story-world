from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from ..generator import find_chapter_scene_path, model_providers, serialize_chapter_response
from ..pictures import world_palette
from ..reading import load_reading, minutes, save_reading, words_in
from ..settings import load_user_settings
from ..storage import WORLDS_DIR, get_current_world, set_current_world
from ..world import init_world, load_world
from .chapters import active_jobs
from .dependencies import get_validated_world_slug
from .world_operations import active_world_operations, check_world_idle

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/worlds", tags=["worlds"])


class WorldCreateRequest(BaseModel):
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

    @field_validator("title", "theme", "memory", "authors_note", "world_instructions")
    @classmethod
    def strip_whitespace(cls, v):
        return v.strip() if v else v


class WorldUpdateRequest(BaseModel):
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

    @field_validator("title", "theme", "memory", "authors_note", "world_instructions")
    @classmethod
    def strip_whitespace(cls, v):
        return v.strip() if v else v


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
    tick: int
    chapter_count: int
    is_current: bool
    cover: Optional[str] = None
    colors: dict
    last_read: Optional[str] = None
    resume: Optional[Resume] = None
    new_chapter: bool = False
    writing: bool = False
    memory: Optional[str] = None
    authors_note: Optional[str] = None
    world_instructions: Optional[str] = None


def _summarize(slug: str, current: Optional[str]) -> WorldResponse:
    cfg, state, dirs = load_world(slug)
    scenes = (find_chapter_scene_path(dirs["base"], slug, chapter) for chapter in reversed(state.chapters))
    reading = load_reading(dirs["base"])
    resume = None
    if state.chapters:
        # After the end of the latest chapter, there is only its choice left to make.
        opened = reading and next((chapter for chapter in state.chapters if chapter.number == reading.chapter), None)
        chapter = opened or state.chapters[0]
        left = 1 - reading.place if reading and opened else 1
        words = words_in(dirs["base"], chapter.filename)
        resume = Resume(chapter=chapter.number, title=chapter.title, minutes=minutes(words * left))
    return WorldResponse(
        **{name: value for name, value in cfg.to_dict().items() if name in WorldResponse.model_fields},
        tick=state.tick,
        chapter_count=len(state.chapters),
        is_current=slug == current,
        cover=next(filter(None, scenes), None),
        colors=world_palette(dirs["base"], cfg, state).to_dict(),
        last_read=reading.at if reading else None,
        resume=resume,
        new_chapter=bool(reading and state.chapters and state.chapters[-1].number > reading.latest),
        writing=active_world_operations.get(slug) in active_jobs,
    )


def _summarize_all() -> list[WorldResponse]:
    current = get_current_world()
    worlds = []
    for folder in WORLDS_DIR.glob("*/"):
        try:
            worlds.append(_summarize(folder.name, current))
        except Exception:
            logger.warning("Skipped %s, which can't be read", folder.name, exc_info=True)
    # The world read last comes first.
    return sorted(worlds, key=lambda world: (world.last_read or "", world.title), reverse=True)


@router.get("", response_model=List[WorldResponse])
async def list_worlds():
    """List all available worlds"""
    return await run_in_threadpool(_summarize_all)


@router.post("", response_model=WorldResponse)
async def create_world(request: WorldCreateRequest):
    """Create a new world"""
    import os
    import shutil

    existing_worlds = len(list(WORLDS_DIR.glob("*/"))) if WORLDS_DIR.exists() else 0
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
        import logging

        logging.warning(f"Failed to check disk space: {e}")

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

    return _summarize(slug, slug)


@router.get("/{slug}", response_model=dict)
async def get_world(world_info: tuple[str, Path] = Depends(get_validated_world_slug)):
    """Get detailed world information including chapters"""
    return await run_in_threadpool(_describe, world_info[0])


def _describe(slug: str) -> dict:
    cfg, state, dirs = load_world(slug)
    reading = load_reading(dirs["base"])
    chapters = [
        {
            **serialize_chapter_response(slug, chapter, scene=find_chapter_scene_path(dirs["base"], slug, chapter)),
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
            "tick": state.tick,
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
        "reading": {"chapter": reading.chapter, "place": reading.place} if reading else None,
        "is_current": slug == get_current_world(),
    }


class ReadingRequest(BaseModel):
    chapter: int = Field(..., ge=0, description="0 before the first chapter")
    place: float = Field(0, ge=0, le=1, description="How much of the chapter is read")


@router.put("/{slug}/reading", status_code=204)
def set_reading(request: ReadingRequest, world_info: tuple[str, Path] = Depends(get_validated_world_slug)) -> None:
    """Remember where the reader is."""
    _, state, dirs = load_world(world_info[0])
    save_reading(dirs["base"], state, request.chapter, request.place)


@router.put("/{slug}/current")
async def set_current(world_info: tuple[str, Path] = Depends(get_validated_world_slug)):
    """Set the current world"""
    slug, world_path = world_info
    set_current_world(slug)
    return {"message": f"Current world set to {slug}"}


@router.put("/{slug}")
async def update_world(
    request: WorldUpdateRequest,
    world_info: tuple[str, Path] = Depends(get_validated_world_slug),
):
    """Update world configuration"""
    slug, world_path = world_info

    from ..world import save_world

    check_world_idle(slug)
    cfg, state, dirs = load_world(slug)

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

    save_world(slug, cfg, state, dirs)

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
    check_world_idle(slug)

    import shutil

    shutil.rmtree(world_path)

    # If this was the current world, unset it
    if get_current_world() == slug:
        from ..storage import CURRENT_FILE

        if CURRENT_FILE.exists():
            CURRENT_FILE.unlink()

    return {"message": f"World {slug} deleted"}
