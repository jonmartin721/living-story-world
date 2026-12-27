from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Callable, Optional, Protocol

from .corrections import keep_corrections
from .exceptions import GenerationStopped, LivingStoryworldError, describe_error
from .generator import (
    cut_short,
    find_chapter_scene_path,
    persist_generated_chapter,
    resolve_image_model,
    serialize_chapter_response,
    take_notes,
    write_chapter,
)
from .image import delete_unused_portraits, illustrate
from .models import ChapterNotes, WorldState
from .narration import delete_unused_narration
from .prompts import Revision, expected_words
from .settings import load_user_settings
from .storage import read_text
from .versions import add_version
from .world import load_world, save_world

logger = logging.getLogger(__name__)


class ProgressSink(Protocol):
    async def put(self, update: dict) -> None:
        ...


class StopSignal(threading.Event):
    """Ends a job. With keep, what is written so far becomes the chapter."""

    keep = False


async def run_chapter_job(
    slug: str,
    request,
    queue: ProgressSink,
    job_id: str,
    executor,
    *,
    chapter_num: Optional[int] = None,
    stop: Optional[StopSignal] = None,
) -> None:
    """Write a chapter, save it, then illustrate it. chapter_num rewrites that chapter instead.

    Setting stop discards the chapter unless stop.keep is set. Once the chapter is saved, it only
    skips the illustration.
    """
    loop = asyncio.get_running_loop()
    stop = stop or StopSignal()

    def in_thread(function, *args) -> asyncio.Future:
        return loop.run_in_executor(executor, partial(function, *args))

    def model_call(function, *args, **kwargs) -> asyncio.Future:
        if stop.is_set():
            raise GenerationStopped
        return _in_own_thread(function, *args, **kwargs)

    try:
        cfg, state, dirs = await in_thread(load_world, slug)
        settings = await in_thread(load_user_settings)

        replaced, latest, revision = None, state, None
        previous = state.chapters[-1] if state.chapters else None
        if chapter_num is not None:
            replaced = next((chapter for chapter in state.chapters if chapter.number == chapter_num), None)
            if replaced is None:
                await queue.put({"stage": "error", "error": f"Chapter {chapter_num} not found"})
                return
            if replaced is not state.chapters[-1]:
                await queue.put(
                    {
                        "stage": "error",
                        "error": "Only the latest chapter can be rerolled. Later chapters depend on it.",
                    }
                )
                return
            # Never prompt a reroll with the chapter being replaced or with a future number.
            context = replaced.entity_context or state.to_dict()
            state = WorldState.from_dict(
                {
                    **context,
                    "next_chapter": chapter_num,
                    "chapters": [chapter.to_dict() for chapter in latest.chapters[:-1]],
                }
            )
            keep_corrections(state, latest, chapter_num)
            if request.change:
                current = await in_thread(read_text, dirs["base"] / "chapters" / replaced.filename)
                revision = Revision(current, request.change)
        elif request.after is not None and request.after != (previous.number if previous else 0):
            written = previous and previous.number > request.after
            reason = f"{request.after + 1} is already written" if written else f"{request.after} is no longer there"
            await queue.put({"stage": "error", "error": f"Chapter {reason}."})
            return
        elif previous:
            previous.own_choice = request.own_choice or None
            offered = {choice.id for choice in previous.choices}
            previous.selected_choice_id = request.choice_id if request.choice_id in offered else None
            if cfg.enable_choices and previous.choices and not previous.chosen:
                await queue.put(
                    {
                        "stage": "error",
                        "error": "Choose what happens next before continuing the story.",
                    }
                )
                return

        number = chapter_num or state.next_chapter
        await queue.put({"stage": "init", "percent": 2, "message": "Starting...", "number": number})
        live = _LiveText(stop)
        words = expected_words(request.chapter_length, revision)
        try:
            writing = model_call(
                write_chapter,
                dirs["base"],
                cfg,
                state,
                chapter_length=request.chapter_length,
                revision=revision,
                settings=settings,
                on_text=live.update,
            )
            draft = await _report(queue, writing, partial(_writing_progress, live, words), stop, live)
        except GenerationStopped:
            unfinished = cut_short(cfg, state, live.text, settings) if stop.keep else None
            if unfinished is None:
                raise
            draft = unfinished
            stop.clear()

        warnings = [draft.warning] if draft.warning else []
        notes, reason = None, ""
        while notes is None:
            live = _LiveText(stop)
            describe = _timer("post-processing", 82, "Updating summary and characters...")
            try:
                reading = model_call(take_notes, cfg, state, draft.markdown, settings=settings, on_text=live.update)
                notes = await _report(queue, reading, describe, stop, live)
            except GenerationStopped:
                if not stop.keep:
                    raise
                stop.clear()
            except Exception as exc:
                logger.warning("No notes for %s", job_id, exc_info=True)
                notes, reason = ChapterNotes(), describe_error(exc, "")
        missing = [] if notes.summary else ["summary"]
        if cfg.enable_choices and not notes.choices:
            missing.append("choices")
        if missing:
            warnings.append(f"Chapter {number} is saved, but it has no {' or '.join(missing)}. {reason}".strip())

        if stop.is_set():
            if not stop.keep:
                raise GenerationStopped
            stop.clear()

        # Publish a new file, then atomically switch world.json to it. The previous version
        # remains readable if saving fails, and the reader can go back to it after success.
        filename = f"chapter-{number:04d}-{uuid.uuid4().hex}.md" if replaced else None
        try:
            chapter = await in_thread(persist_generated_chapter, dirs["base"], state, draft, notes, number, filename)
        except OSError as exc:
            raise _NotSaved(number, exc, draft.markdown) from exc
        chapter.generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        if replaced:
            # Also for people who first appeared in the chapter that is replaced
            keep_corrections(state, latest, number)
            add_version(chapter, latest)
            chapter.image_model_used = replaced.image_model_used
            prior_scene = find_chapter_scene_path(dirs["base"], slug, replaced)
            chapter.scene_filename = prior_scene.removeprefix(f"/worlds/{slug}/media/scenes/") if prior_scene else ""

        # The story is safe from here on: a failed illustration must not cost the reader a chapter.
        try:
            await in_thread(save_world, slug, cfg, state, dirs)
        except OSError as exc:
            file = dirs["base"] / "chapters" / chapter.filename
            raise _NotSaved(number, exc, draft.markdown, file) from exc

        if chapter.image_prompt and not request.no_images and settings.image_provider != "none":
            subject = "the picture"

            def on_portrait(name: Optional[str]) -> None:
                nonlocal subject
                subject = name or "the picture"

            def drawing_progress(seconds: int) -> dict:
                return {"stage": "image", "percent": 92, "message": f"Drawing {subject}... {seconds}s"}

            try:
                try:
                    drawing = model_call(
                        illustrate,
                        dirs["base"],
                        resolve_image_model(cfg, settings),
                        cfg.style_pack,
                        chapter.image_prompt,
                        state,
                        settings,
                        chapter.number,
                        stop=stop,
                        on_portrait=on_portrait,
                    )
                    image = await _report(queue, drawing, drawing_progress, stop)
                    chapter.scene_filename = image.image_path.relative_to(dirs["base"] / "media" / "scenes").as_posix()
                    chapter.image_model_used = image.model
                finally:
                    # Portraits that were finished are kept even if the scene was not.
                    await in_thread(save_world, slug, cfg, state, dirs)
            except GenerationStopped:
                logger.info("Illustration skipped for %s", job_id)
            except Exception as exc:
                logger.exception("Illustration failed for %s", job_id)
                reason = describe_error(exc, "Something went wrong while drawing it.")
                warnings.append(f"Chapter {number} is saved, but its picture failed. {reason}")
        if replaced:
            await in_thread(delete_unused_portraits, dirs["base"], state)
            await in_thread(delete_unused_narration, dirs["base"], state)

        scene = find_chapter_scene_path(dirs["base"], slug, chapter)
        chapter_data = serialize_chapter_response(slug, chapter, scene=scene)
        if warnings:
            chapter_data["warning"] = "\n".join(warnings)
        await queue.put({"stage": "complete", "percent": 100, "message": "Chapter saved", "chapter": chapter_data})
    except GenerationStopped:
        await queue.put({"stage": "stopped"})
    except Exception as exc:
        logger.exception("Chapter job failed for %s", job_id)
        await queue.put(
            {
                "stage": "error",
                "error": describe_error(exc, "Something went wrong while writing. The log has the details."),
                "unsaved": exc.chapter if isinstance(exc, _NotSaved) else None,
                "job_id": job_id,
            }
        )


class _NotSaved(LivingStoryworldError):
    """The chapter comes along, so that the reader can still copy it."""

    def __init__(self, number: int, reason: OSError, chapter: str, file: Optional[Path] = None) -> None:
        super().__init__(
            f"Chapter {number} could not be saved: {reason.strerror or reason}",
            help_text=f"Its text is in {file}" if file else None,
        )
        self.chapter = chapter


def _in_own_thread(function, *args, **kwargs) -> asyncio.Future:
    """Run a call to a model outside the shared pool.

    After Stop, the call holds its thread until the model sends its next piece of text. In a
    shared pool a few of those would block every other job.
    """
    future: concurrent.futures.Future = concurrent.futures.Future()

    def run():
        try:
            future.set_result(function(*args, **kwargs))
        except BaseException as exc:
            future.set_exception(exc)

    threading.Thread(target=run, daemon=True).start()
    return asyncio.wrap_future(future)


class _LiveText:
    """The reply so far, written by the model's thread and read by the job until it stops the model."""

    def __init__(self, stop: threading.Event) -> None:
        self.text = ""
        self.replying = False
        self.stopped = False
        self._stop = stop

    def update(self, text: str) -> None:
        if self.stopped or self._stop.is_set():
            raise GenerationStopped
        self.replying = True
        self.text = text


def _writing_progress(live: _LiveText, target: int, seconds: int) -> dict:
    text = live.text
    words = len(text.split())
    before_words = "Planning the chapter" if live.replying else "Waiting for the model"
    return {
        "stage": "text",
        "percent": 5 + int(75 * min(words / target, 1)),
        "message": f"{words:,} words" if words else f"{before_words}... {seconds}s",
        "text": text,
    }


def _timer(stage: str, percent: int, message: str) -> Callable[[int], dict]:
    return lambda seconds: {"stage": stage, "percent": percent, "message": f"{message} {seconds}s"}


async def _report(
    queue: ProgressSink,
    work: asyncio.Future,
    describe: Callable[[int], dict],
    stop: threading.Event,
    live: Optional[_LiveText] = None,
):
    """Pass on describe(seconds so far) whenever it changes, until the work is done or stopped."""
    started, latest = time.monotonic(), None
    while True:
        if stop.is_set():
            # A thread cannot be interrupted. It ends at its next piece of text, unwatched.
            if live:
                live.stopped = True
            work.add_done_callback(lambda finished: finished.cancelled() or finished.exception())
            raise GenerationStopped
        done = work.done()
        update = describe(int(time.monotonic() - started))
        if update != latest:
            await queue.put(update)
            latest = update
        if done:
            return await work
        await asyncio.wait({work}, timeout=0.1)
