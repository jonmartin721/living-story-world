from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from functools import partial
from typing import Optional, Protocol

from .exceptions import describe_error
from .generator import (
    find_chapter_scene_path,
    generate_chapter_draft,
    generate_chapter_summary,
    persist_generated_chapter,
    resolve_image_model,
    serialize_chapter_response,
)
from .image import generate_scene_result
from .models import Chapter, WorldState
from .settings import load_user_settings
from .world import load_world, save_world

logger = logging.getLogger(__name__)


class ProgressSink(Protocol):
    async def put(self, update: dict) -> None:
        ...


async def run_chapter_job(
    slug: str,
    request,
    queue: ProgressSink,
    job_id: str,
    executor,
    *,
    chapter_num: Optional[int] = None,
) -> None:
    try:
        loop = asyncio.get_event_loop()

        await queue.put({"stage": "init", "percent": 5, "message": "Loading world..."})
        cfg, state, dirs = await loop.run_in_executor(executor, load_world, slug)

        settings = await loop.run_in_executor(executor, load_user_settings)
        include_images = not request.no_images and settings.image_provider != "none"

        existing_chapter = None
        chapter_index = None
        reroll = chapter_num is not None
        if reroll:
            for index, chapter in enumerate(state.chapters):
                if chapter.number == chapter_num:
                    existing_chapter = chapter
                    chapter_index = index
                    break
            if existing_chapter is None:
                await queue.put(
                    {"stage": "error", "error": f"Chapter {chapter_num} not found"}
                )
                return
            if chapter_index != len(state.chapters) - 1:
                await queue.put(
                    {
                        "stage": "error",
                        "error": "Only the latest chapter can be rerolled. Later chapters depend on it.",
                    }
                )
                return
            # Never prompt a reroll with the chapter being replaced or with a future number.
            context = existing_chapter.entity_context or state.to_dict()
            state = WorldState.from_dict(
                {
                    **context,
                    "next_chapter": chapter_num,
                    "chapters": [
                        chapter.to_dict() for chapter in state.chapters[:chapter_index]
                    ],
                }
            )
        elif cfg.enable_choices and state.chapters:
            previous = state.chapters[-1]
            if previous.choices and not previous.selected_choice_id:
                await queue.put(
                    {
                        "stage": "error",
                        "error": "Choose what happens next before continuing the story.",
                    }
                )
                return

        await queue.put(
            {"stage": "text", "percent": 10, "message": "Generating chapter text..."}
        )

        text_start = time.time()
        text_future = loop.run_in_executor(
            executor,
            partial(
                generate_chapter_draft,
                cfg,
                state,
                chapter_length=request.chapter_length,
            ),
        )
        await _watch_progress(
            queue,
            text_future,
            stage="text",
            start_percent=10,
            end_percent=85,
            estimated_duration=40.0,
            label="Chapter text",
        )
        draft = await text_future
        text_duration = time.time() - text_start
        logger.info("Text generation completed: %.2fs", text_duration)

        await queue.put(
            {
                "stage": "post-processing",
                "percent": 88,
                "message": "Generating summary...",
            }
        )
        ai_summary = await generate_chapter_summary(draft.markdown, cfg)

        target_chapter_number = chapter_num or state.next_chapter
        await queue.put(
            {"stage": "saving", "percent": 90, "message": "Saving chapter..."}
        )
        chapter = await loop.run_in_executor(
            executor,
            partial(
                persist_generated_chapter,
                dirs["base"],
                cfg,
                state,
                draft,
                target_chapter_number,
                # Publish a new file, then atomically switch world.json to it. The previous
                # revision remains readable if saving fails, and is retained after success.
                filename=(
                    f"chapter-{target_chapter_number:04d}-{uuid.uuid4().hex}.md"
                    if reroll
                    else None
                ),
                write_scene_request=include_images,
            ),
        )

        chapter.generated_at = (
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        )
        chapter.ai_summary = ai_summary or draft.summary
        if existing_chapter:
            chapter.image_model_used = existing_chapter.image_model_used
            prior_scene = find_chapter_scene_path(dirs["base"], slug, existing_chapter)
            chapter.scene_filename = prior_scene.removeprefix(f"/worlds/{slug}/media/scenes/") if prior_scene else ""

        # The story is safe from here on: a failed illustration must not cost the reader a chapter.
        await loop.run_in_executor(executor, save_world, slug, cfg, state, dirs)

        warning = None
        if include_images and (draft.image_prompt or draft.scene_prompt):
            try:
                await _illustrate(queue, executor, cfg, dirs, chapter, new_version=reroll)
                await loop.run_in_executor(executor, save_world, slug, cfg, state, dirs)
            except Exception as exc:
                logger.exception("Illustration failed for %s", job_id)
                reason = describe_error(exc, "Something went wrong while drawing it.")
                warning = f"The chapter is saved, but its illustration failed. {reason}"

        scene = find_chapter_scene_path(dirs["base"], slug, chapter)

        chapter_data = serialize_chapter_response(slug, chapter, scene=scene)
        if warning:
            chapter_data["warning"] = warning
        await queue.put(
            {
                "stage": "complete",
                "percent": 100,
                "message": (
                    "Chapter complete!" if not reroll else "Chapter regenerated!"
                ),
                "chapter": chapter_data,
            }
        )
    except Exception as exc:
        logger.exception("Chapter job failed for %s", job_id)
        await queue.put(
            {
                "stage": "error",
                "error": describe_error(exc, "Something went wrong while writing. The log has the details."),
                "job_id": job_id,
            }
        )


async def _illustrate(queue: ProgressSink, executor, cfg, dirs, chapter: Chapter, *, new_version: bool) -> None:
    loop = asyncio.get_running_loop()
    settings = await loop.run_in_executor(executor, load_user_settings)
    model = await loop.run_in_executor(executor, resolve_image_model, cfg, settings)
    future = loop.run_in_executor(
        executor,
        partial(
            generate_scene_result,
            dirs["base"],
            model,
            cfg.style_pack,
            chapter.image_prompt or chapter.scene_prompt or "",
            chapter.number,
            "16:9",
            new_version,
            revision=True,
        ),
    )
    await _watch_progress(
        queue,
        future,
        stage="image",
        start_percent=92,
        end_percent=99,
        estimated_duration=30.0,
        label="Illustration",
    )
    result = await future
    chapter.scene_filename = result.image_path.relative_to(dirs["base"] / "media" / "scenes").as_posix()
    chapter.image_model_used = result.model


async def _watch_progress(
    queue: ProgressSink,
    future,
    *,
    stage: str,
    start_percent: int,
    end_percent: int,
    estimated_duration: float,
    label: str,
) -> None:
    start_time = time.time()
    update_interval = 0.5
    while not future.done():
        elapsed = time.time() - start_time
        progress_ratio = min(elapsed / estimated_duration, 1.0)
        eased_progress = 1 - (1 - progress_ratio) ** 2
        current_percent = int(
            start_percent + (end_percent - start_percent) * eased_progress
        )
        await queue.put(
            {
                "stage": stage,
                "percent": current_percent,
                "message": f"{label}... ({elapsed:.0f}s)",
            }
        )
        try:
            await asyncio.wait_for(asyncio.shield(future), timeout=update_interval)
            break
        except asyncio.TimeoutError:
            continue
