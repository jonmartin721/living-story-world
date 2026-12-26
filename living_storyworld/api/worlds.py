from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..generator import find_chapter_scene_path, model_providers, serialize_chapter_response
from ..settings import load_user_settings
from ..storage import WORLDS_DIR, get_current_world, set_current_world
from ..world import init_world, load_world
from .dependencies import get_validated_world_slug
from .world_operations import check_world_idle

router = APIRouter(prefix="/api/worlds", tags=["worlds"])


class WorldCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, description="World title")
    theme: str = Field(
        ..., min_length=1, max_length=1000, description="World theme/description"
    )
    style_pack: Optional[str] = Field(default=None, max_length=100)
    maturity_level: Optional[str] = Field(default=None, max_length=20)
    preset: Optional[str] = Field(default=None, max_length=50)
    enable_choices: bool = Field(default=False)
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
    memory: Optional[str] = None
    authors_note: Optional[str] = None
    world_instructions: Optional[str] = None


@router.get("", response_model=List[WorldResponse])
async def list_worlds():
    """List all available worlds"""
    worlds = []
    current = get_current_world()

    for world_dir in WORLDS_DIR.glob("*/"):
        if world_dir.is_dir():
            try:
                cfg, state, _ = load_world(world_dir.name)
                scenes = (find_chapter_scene_path(world_dir, cfg.slug, chapter) for chapter in reversed(state.chapters))
                worlds.append(
                    WorldResponse(
                        title=cfg.title,
                        slug=cfg.slug,
                        theme=cfg.theme,
                        style_pack=cfg.style_pack,
                        text_model=cfg.text_model,
                        image_model=cfg.image_model,
                        maturity_level=getattr(cfg, "maturity_level", "general"),
                        preset=getattr(cfg, "preset", "cozy-adventure"),
                        enable_choices=getattr(cfg, "enable_choices", False),
                        tick=state.tick,
                        chapter_count=len(state.chapters),
                        is_current=(cfg.slug == current),
                        cover=next(filter(None, scenes), None),
                        memory=getattr(cfg, "memory", None),
                        authors_note=getattr(cfg, "authors_note", None),
                        world_instructions=getattr(cfg, "world_instructions", None),
                    )
                )
            except Exception:
                # Skip invalid worlds
                pass

    return worlds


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

    cfg, state, _ = load_world(slug)
    return WorldResponse(
        title=cfg.title,
        slug=cfg.slug,
        theme=cfg.theme,
        style_pack=cfg.style_pack,
        text_model=cfg.text_model,
        image_model=cfg.image_model,
        maturity_level=cfg.maturity_level,
        preset=cfg.preset,
        enable_choices=cfg.enable_choices,
        tick=state.tick,
        chapter_count=len(state.chapters),
        is_current=True,
        memory=cfg.memory,
        authors_note=cfg.authors_note,
        world_instructions=cfg.world_instructions,
    )


@router.get("/{slug}", response_model=dict)
async def get_world(world_info: tuple[str, Path] = Depends(get_validated_world_slug)):
    """Get detailed world information including chapters"""
    slug, world_path = world_info
    cfg, state, dirs = load_world(slug)

    chapters = [
        serialize_chapter_response(
            slug,
            chapter,
            scene=find_chapter_scene_path(dirs["base"], slug, chapter),
        )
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
        "is_current": slug == get_current_world(),
    }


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
