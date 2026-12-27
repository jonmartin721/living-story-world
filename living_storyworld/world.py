from __future__ import annotations

import json
import shutil
from contextlib import suppress
from pathlib import Path
from typing import Callable, Optional, TypeVar

from .exceptions import LivingStoryworldError
from .models import WorldConfig, WorldState
from .settings import load_user_settings
from .storage import (
    new_world,
    read_text,
    set_current_world,
    world_dirs,
    write_json,
)

T = TypeVar("T")


def init_world(
    title: str,
    theme: str,
    style_pack: Optional[str] = None,
    slug: Optional[str] = None,
    image_model: Optional[str] = None,
    maturity_level: Optional[str] = None,
    preset: Optional[str] = None,
    enable_choices: bool = False,
    memory: Optional[str] = None,
    authors_note: Optional[str] = None,
    world_instructions: Optional[str] = None,
) -> str:
    # Load user settings to get proper defaults
    settings = load_user_settings()

    with new_world(title, slug) as slug:
        dirs = world_dirs(slug, create_new=True)
        cfg = WorldConfig(
            title=title,
            slug=slug,
            theme=theme,
            style_pack=style_pack or settings.default_style_pack,
            image_model=image_model or "",
            image_provider=settings.image_provider if image_model and settings.image_provider != "none" else "",
            maturity_level=maturity_level or settings.default_maturity_level,
            preset=preset or settings.default_preset,
            enable_choices=enable_choices,
            memory=memory,
            authors_note=authors_note,
            world_instructions=world_instructions,
        )
        try:
            save_world(slug, cfg, WorldState(), dirs)
        except OSError:
            # Half a world could not be opened, and its name would be taken.
            shutil.rmtree(dirs["base"], ignore_errors=True)
            raise
    # Only the command line needs it, and the world is there either way.
    with suppress(OSError):
        set_current_world(slug)
    return slug


class DamagedWorldError(LivingStoryworldError):
    """A world's files are missing or can't be read."""


def load_world(slug: str) -> tuple[WorldConfig, WorldState, dict]:
    """Load a world, or raise DamagedWorldError."""
    dirs = world_dirs(slug)
    cfg = _load(dirs["base"] / "config.json", WorldConfig.from_dict)
    # A copied or renamed folder is a world of its own.
    cfg.slug = slug
    return cfg, _load(dirs["base"] / "world.json", WorldState.from_dict), dirs


def _load(path: Path, read: Callable[[dict], T]) -> T:
    if not path.exists():
        raise DamagedWorldError(f"{path} is missing", user_message=f"Its {path.name} is missing")
    try:
        return read(json.loads(read_text(path)))
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        raise DamagedWorldError(f"{path}: {exc}", user_message=f"Its {path.name} is damaged") from exc


class StoryChangedError(LivingStoryworldError):
    def __init__(self) -> None:
        super().__init__("The story has changed since you opened it", help_text="Take a look at it, then try again")


def check_latest(state: WorldState, shown: Optional[str]) -> None:
    """Refuse a change from a page that is out of date.

    shown is the file of the latest chapter on the page, empty for none. None does not check.
    """
    if shown is not None and shown != (state.chapters[-1].filename if state.chapters else ""):
        raise StoryChangedError()


def save_world(
    slug: str, cfg: WorldConfig, state: WorldState, dirs: Optional[dict] = None
) -> None:
    if dirs is None:
        dirs = world_dirs(slug)
    save_config(cfg, dirs)
    write_json(dirs["base"] / "world.json", state.to_dict())


def save_config(cfg: WorldConfig, dirs: dict) -> None:
    write_json(dirs["base"] / "config.json", cfg.to_dict())
