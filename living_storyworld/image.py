from __future__ import annotations

import logging
import re
import shutil
import tempfile
import threading
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Callable, Optional, Sequence

from .config import SCENE_FRAMING, STYLE_PACKS
from .exceptions import GenerationStopped, LivingStoryworldError, handle_api_error
from .generator import resolve_image_model
from .memory import people_in, with_looks
from .models import Character, WorldConfig, WorldState
from .pictures import delete_small_copies, scene_file, trim_paper
from .providers import get_image_provider
from .providers.catalog import IMAGE_PROVIDERS
from .providers.image import ImageGenerationResult, ImageProvider
from .settings import UserSettings, get_api_key_for_provider
from .storage import delete_file, make_folder
from .world import save_world

logger = logging.getLogger(__name__)

# FLUX.2 klein takes no more pictures than this.
MAX_REFERENCES = 4

BELOW_THE_WAIST = re.compile(
    r"\b(trousers|pants|jeans|slacks|leggings|tights|breeches|shorts|skirt|kilt|socks|stockings"
    r"|boots?|shoes?|sandals|sneakers|trainers|slippers|heels)\b(?!-)",
    re.IGNORECASE,
)


class NothingToDraw(LivingStoryworldError):
    """Pictures are off, there is no such chapter, or nothing says what its picture should show."""


def _provider(settings: UserSettings) -> ImageProvider:
    name = settings.image_provider
    if name == "none":
        raise NothingToDraw("Illustrations are turned off", help_text="Choose what draws them in Settings")
    try:
        return get_image_provider(name, api_key=get_api_key_for_provider(name, settings), settings=settings)
    except Exception as exc:
        raise handle_api_error(exc, IMAGE_PROVIDERS[name]["name"]) from exc


def _draw(
    base_dir: Path,
    prompt: str,
    out: Path,
    model: str,
    aspect_ratio: str,
    settings: UserSettings,
    references: Sequence[Path] = (),
    stop: Optional[threading.Event] = None,
) -> ImageGenerationResult:
    provider = _provider(settings)
    # Drawn outside the world's folder, which may be deleted by the time a skipped image is done.
    with tempfile.TemporaryDirectory() as folder:
        drawn = Path(folder) / out.name
        try:
            result = provider.generate(
                prompt=prompt, output_path=drawn, aspect_ratio=aspect_ratio, model=model, references=references
            )
        except Exception as exc:
            logger.warning("Image generation failed with %s: %s", settings.image_provider, exc)
            raise handle_api_error(exc, IMAGE_PROVIDERS[settings.image_provider]["name"]) from exc
        logger.info(
            "Generated image using %s (%s), estimated cost in USD: %s",
            result.provider,
            result.model,
            result.estimated_cost,
        )
        if stop and stop.is_set():
            raise GenerationStopped
        make_folder(base_dir, out.parent)
        shutil.move(drawn, out)
    return result


def _portrait_path(base_dir: Path, name: str) -> Path:
    return base_dir / "media" / "portraits" / name


def _looks_above_the_waist(looks: str) -> str:
    """Leave out trousers and shoes, which make a model draw all of a person and not only their face."""
    # Every other piece is what joins the ones around it.
    first, *rest = re.split(r"(,\s*(?:and\s+)?|\s+and\s+)", looks)
    kept, cut = "", False
    for joint, part in [("", first), *zip(rest[::2], rest[1::2])]:
        above = part
        while BELOW_THE_WAIST.search(above):
            before = re.match(r"(.*)\s(?:wearing|in|with|over|under|tucked into)\s", above)
            above = before[1] if before else ""
        if above:
            kept += (", " if cut and kept else joint if kept else "") + above
            cut = False
        cut = cut or above != part
    return kept or looks


def draw_portrait(
    base_dir: Path,
    image_model: str,
    style_pack: str,
    person: Character,
    settings: UserSettings,
    stop: Optional[threading.Event] = None,
    looks: Optional[str] = None,
) -> None:
    """Draw a person from their looks, or give them new ones, and make it their portrait."""
    style = STYLE_PACKS.get(style_pack, STYLE_PACKS["storybook-ink"])
    looks = looks or person.looks or ""
    seen = _looks_above_the_waist(looks.strip().rstrip("."))
    prompt = (
        f"{style} Close-up portrait, head and shoulders filling the frame. {seen}, facing the viewer. "
        "Plain light background."
    )
    # Not after their id: in older worlds that can be anything the model wrote.
    name = f"{uuid.uuid4().hex}.png"
    _draw(base_dir, prompt, _portrait_path(base_dir, name), image_model, "3:4", settings, stop=stop)
    if person.portrait:
        # The looks may have been corrected since it was drawn.
        person.previous_portrait, person.previous_looks = person.portrait, person.drawn_from or person.looks
    person.portrait, person.looks, person.drawn_from = name, looks, looks


def delete_unused_pictures(base_dir: Path, state: WorldState) -> None:
    """Delete the portraits and scenes that can't be brought back anymore."""
    versions = [version for chapter in state.chapters for version in chapter.other_versions]
    # Someone may look different in another version of a chapter, or only be in that one.
    people = [person for world in (state.entities(), *(v.after for v in versions)) for person in world["characters"].values()]
    people += [person.to_dict() for person in state.absent_characters.values()]
    used = {person.get(field) for person in people for field in ("portrait", "previous_portrait")}
    for path in (base_dir / "media" / "portraits").glob("*.png"):
        if path.name not in used:
            _delete_picture(base_dir, path)
    used = {
        name
        for chapter in (*state.chapters, *(version.chapter for version in versions))
        for name in (chapter.scene_filename, chapter.previous_scene)
    }
    scenes = base_dir / "media" / "scenes"
    # Pictures without the number of a chapter were asked for on their own, so those stay.
    for path in scenes.glob("revisions/*/scene-[0-9][0-9][0-9][0-9]-*.png"):
        if path.relative_to(scenes).as_posix() not in used:
            _delete_picture(base_dir, path)
            with suppress(OSError):
                path.parent.rmdir()


def _delete_picture(base_dir: Path, path: Path) -> None:
    delete_small_copies(base_dir, path.stem)
    delete_file(path)


def illustrate(
    base_dir: Path,
    image_model: str,
    style_pack: str,
    scene: str,
    state: WorldState,
    settings: UserSettings,
    chapter_num: Optional[int] = None,
    *,
    stop: Optional[threading.Event] = None,
    on_portrait: Callable[[Optional[str]], None] = lambda name: None,
) -> ImageGenerationResult:
    """Draw a scene in which everyone looks the way they did before.

    With a service that can copy people from pictures, whoever is new gets a portrait first.
    on_portrait gets their name, then None once the scene itself is next.
    """
    people = people_in(scene, state)
    pictured: list[Character] = []
    if _provider(settings).takes_references:
        there = {person.id for person in people}
        for person in state.characters.values():
            new = person.looks and not person.portrait
            if new and (person.id in there or (chapter_num and person.last_seen == chapter_num)):
                on_portrait(person.name)
                draw_portrait(base_dir, image_model, style_pack, person, settings, stop)
        on_portrait(None)
        # A portrait from before their looks were corrected would show the old ones.
        with_portrait = [
            person
            for person in people
            if person.portrait
            and person.drawn_from in (None, person.looks)
            and _portrait_path(base_dir, person.portrait).exists()
        ]
        pictured = with_portrait[:MAX_REFERENCES]
    prompt = with_looks(scene, state, pictured)
    style = STYLE_PACKS.get(style_pack, STYLE_PACKS["storybook-ink"])
    # A folder of its own, so that a new picture never replaces the one a chapter still uses.
    drawing = uuid.uuid4().hex
    name = f"scene-{chapter_num:04d}-{drawing[:8]}.png" if chapter_num else f"scene-{drawing[:8]}.png"
    out = base_dir / "media" / "scenes" / "revisions" / drawing / name
    result = _draw(
        base_dir,
        " ".join(filter(None, [style, SCENE_FRAMING.get(style_pack), prompt])),
        out,
        image_model,
        "16:9",
        settings,
        [_portrait_path(base_dir, person.portrait or "") for person in pictured],
        stop,
    )
    try:
        trim_paper(out)
    except (OSError, ValueError, SyntaxError) as exc:
        logger.warning("Kept the edges of %s: %s", out.name, exc)
    return ImageGenerationResult(out, result.provider, result.model, result.estimated_cost)


def redraw(
    slug: str,
    cfg: WorldConfig,
    state: WorldState,
    dirs: dict,
    settings: UserSettings,
    chapter_num: Optional[int] = None,
    prompt: Optional[str] = None,
) -> ImageGenerationResult:
    """Draw a chapter's scene, or only a prompt, and save the world. The chapter's old picture can be brought back."""
    base_dir = dirs["base"]
    chapter = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
    if chapter_num is not None and not chapter:
        raise NothingToDraw(f"There is no chapter {chapter_num}")
    scene = prompt or (chapter and (chapter.image_prompt or chapter.scene_prompt))
    if not scene:
        raise NothingToDraw("There is no description of what to draw")
    try:
        result = illustrate(
            base_dir, resolve_image_model(cfg, settings), cfg.style_pack, scene, state, settings, chapter_num
        )
        if chapter:
            scenes = base_dir / "media" / "scenes"
            replaced = scene_file(base_dir, slug, chapter)
            chapter.previous_scene = replaced.relative_to(scenes).as_posix() if replaced else None
            chapter.previous_image_model, chapter.image_model_used = chapter.image_model_used, result.model
            chapter.scene_filename = result.image_path.relative_to(scenes).as_posix()
    finally:
        # Portraits that were finished are kept even if the scene was not.
        save_world(slug, cfg, state, dirs)
    delete_unused_pictures(base_dir, state)
    return result
