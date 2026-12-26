from __future__ import annotations

import asyncio
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..chapter_jobs import ProgressSink, run_chapter_job
from ..generator import find_chapter_scene_path, serialize_chapter_response
from ..image import delete_unused_portraits
from ..memory import keep_appearances
from ..models import Chapter, WorldState
from ..narration import delete_unused_narration
from ..pictures import delete_small_copies
from ..storage import WORLDS_DIR, delete_file, validate_slug
from ..versions import use_version
from ..world import load_world, save_world
from .chapter_progress import ChapterProgress
from .dependencies import get_validated_world_slug, load_world_async
from .world_operations import active_world_operations, check_world_idle, world_operation

router = APIRouter(prefix="/api/worlds/{slug}/chapters", tags=["chapters"])

executor = ThreadPoolExecutor(max_workers=4)
active_jobs: Dict[str, ChapterProgress] = {}
_JOB_TTL = 600
_MAX_FINISHED_JOBS = 100
active_slug_jobs = active_world_operations


class ChapterOptions(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    no_images: bool = False
    chapter_length: str = Field(
        default="medium", description="Chapter length: short, medium, or long"
    )


class ChapterGenerateRequest(ChapterOptions):
    after: Optional[int] = Field(
        default=None, ge=0, description="The chapter it follows, 0 for none. Anything but the latest one is refused"
    )
    choice_id: Optional[str] = Field(default=None, description="ID of the choice made at the end of the previous chapter")
    own_choice: Optional[str] = Field(default=None, max_length=2000, description="What happens next, instead of a choice")


class ChapterRewriteRequest(ChapterOptions):
    change: Optional[str] = Field(default=None, max_length=2000, description="What to change, or none to start over")


class StopRequest(BaseModel):
    keep: bool = Field(False, description="Make what is written so far the chapter")


class VersionRequest(BaseModel):
    version: int = Field(..., ge=1)


def _claim_job_slot(slug: str) -> None:
    check_world_idle(slug)


async def _run_job_with_cleanup(
    slug: str,
    request: ChapterOptions,
    queue: ProgressSink,
    job_id: str,
    *,
    chapter_num: Optional[int] = None,
) -> None:
    try:
        await run_chapter_job(
            slug,
            request,
            queue,
            job_id,
            executor,
            chapter_num=chapter_num,
            stop=queue.stop if isinstance(queue, ChapterProgress) else None,
        )
    finally:
        if isinstance(queue, ChapterProgress):
            if queue.finished_at is None:
                await queue.put({"stage": "error", "error": "Generation stopped before completing."})
            _prune_jobs()
            asyncio.get_running_loop().call_later(_JOB_TTL + 1, _prune_jobs)
        if active_slug_jobs.get(slug) == job_id:
            active_slug_jobs.pop(slug, None)


@router.post("")
async def start_chapter_generation(slug: str, request: ChapterGenerateRequest):
    try:
        slug = validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not (WORLDS_DIR / slug).exists():
        raise HTTPException(status_code=404, detail="World not found")

    _claim_job_slot(slug)
    job_id = str(uuid.uuid4())
    _prune_jobs()
    queue = ChapterProgress(slug, job_id)
    active_jobs[job_id] = queue
    active_slug_jobs[slug] = job_id
    asyncio.create_task(_run_job_with_cleanup(slug, request, queue, job_id))
    return {"job_id": job_id}


def _prune_jobs() -> None:
    finished = sorted(
        ((job.finished_at, job_id) for job_id, job in active_jobs.items() if job.finished_at is not None),
    )
    for index, (finished_at, job_id) in enumerate(finished):
        if time.monotonic() - finished_at >= _JOB_TTL or index < len(finished) - _MAX_FINISHED_JOBS:
            active_jobs.pop(job_id, None)


def _get_job(slug: str, job_id: str) -> ChapterProgress:
    try:
        validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _prune_jobs()
    job = active_jobs.get(job_id)
    if job is None or job.slug != slug:
        raise HTTPException(status_code=404, detail="Job not found or expired")
    return job


@router.get("/jobs/current")
async def current_chapter_job(slug: str):
    try:
        validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    job_id = active_slug_jobs.get(slug)
    job = active_jobs.get(job_id) if job_id else None
    return job.snapshot() if job and job.finished_at is None else None


@router.get("/jobs/{job_id}")
async def chapter_job_status(slug: str, job_id: str):
    return _get_job(slug, job_id).snapshot()


@router.post("/jobs/{job_id}/stop")
async def stop_chapter_job(slug: str, job_id: str, request: Optional[StopRequest] = None):
    """End the writing, or skip the illustration once the chapter is saved."""
    stop = _get_job(slug, job_id).stop
    stop.keep = bool(request and request.keep)
    stop.set()
    return {"message": "Stopping"}


@router.get("/stream/{job_id}")
async def stream_chapter_progress(slug: str, job_id: str):
    job = _get_job(slug, job_id)

    async def event_stream():
        async for update in job.updates():
            if update is None:
                yield ": keepalive\n\n"
            elif update["stage"] == "complete":
                yield f"event: complete\ndata: {json.dumps(update['chapter'])}\n\n"
            elif update["stage"] == "error":
                yield f"event: error\ndata: {json.dumps({'error': update['error']})}\n\n"
            elif update["stage"] == "stopped":
                yield "event: stopped\ndata: {}\n\n"
            elif update["stage"] == "draft":
                yield f"event: draft\ndata: {json.dumps({'text': update['text'], 'append': update['append']})}\n\n"
            else:
                yield f"event: progress\ndata: {json.dumps(update)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/{chapter_num}/content")
async def get_chapter_content(slug: str, chapter_num: int):
    try:
        slug = validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not (WORLDS_DIR / slug).exists():
        raise HTTPException(status_code=404, detail="World not found")

    loop = asyncio.get_event_loop()
    _, state, dirs = await loop.run_in_executor(executor, load_world, slug)
    chapter_file = next(
        (
            chapter.filename
            for chapter in state.chapters
            if chapter.number == chapter_num
        ),
        None,
    )
    if not chapter_file:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter_path = dirs["base"] / "chapters" / chapter_file
    if not chapter_path.exists():
        raise HTTPException(status_code=404, detail="Chapter file not found")

    content = await loop.run_in_executor(executor, chapter_path.read_text, "utf-8")
    return {"content": content}


@router.put("/{chapter_num}/version")
async def choose_version(
    chapter_num: int, request: VersionRequest, world_info: tuple[str, Path] = Depends(get_validated_world_slug)
) -> dict:
    """Go back to another version of the latest chapter."""
    slug, _ = world_info
    with world_operation(slug):
        cfg, state, dirs = await load_world_async(slug)
        if not state.chapters or state.chapters[-1].number != chapter_num:
            raise HTTPException(
                status_code=409, detail="Only the latest chapter's version can be changed. Later chapters depend on it."
            )
        if request.version != state.chapters[-1].version:
            try:
                use_version(state, request.version)
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            await asyncio.get_running_loop().run_in_executor(executor, save_world, slug, cfg, state, dirs)
        chapter = state.chapters[-1]
        return serialize_chapter_response(slug, chapter, scene=find_chapter_scene_path(dirs["base"], slug, chapter))


@router.put("/{chapter_num}/reroll")
async def reroll_chapter(
    slug: str, chapter_num: int, request: Optional[ChapterRewriteRequest] = None
):
    try:
        slug = validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not (WORLDS_DIR / slug).exists():
        raise HTTPException(status_code=404, detail="World not found")

    _claim_job_slot(slug)
    job_id = str(uuid.uuid4())
    _prune_jobs()
    queue = ChapterProgress(slug, job_id)
    active_jobs[job_id] = queue
    active_slug_jobs[slug] = job_id
    asyncio.create_task(
        _run_job_with_cleanup(
            slug,
            request or ChapterRewriteRequest(),
            queue,
            job_id,
            chapter_num=chapter_num,
        )
    )
    return {"job_id": job_id}


@router.delete("/{chapter_num}")
async def delete_chapter(slug: str, chapter_num: int):
    with world_operation(slug):
        return await _delete_chapter(slug, chapter_num)


async def _delete_chapter(slug: str, chapter_num: int):
    try:
        slug = validate_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not (WORLDS_DIR / slug).exists():
        raise HTTPException(status_code=404, detail="World not found")

    loop = asyncio.get_event_loop()
    cfg, state, dirs = await loop.run_in_executor(executor, load_world, slug)

    chapter_index = None
    chapter = None
    for index, item in enumerate(state.chapters):
        if item.number == chapter_num:
            chapter_index = index
            chapter = item
            break

    if chapter_index is None or chapter is None:
        raise HTTPException(status_code=404, detail="Chapter not found")
    if chapter_index != len(state.chapters) - 1:
        raise HTTPException(
            status_code=409,
            detail="Only the latest chapter can be deleted. Later chapters depend on it.",
        )

    state.chapters.pop(chapter_index)
    state.next_chapter = chapter_num
    if chapter.entity_context is not None:
        restored = WorldState.from_dict(chapter.entity_context)
        keep_appearances(restored, state)
        state.characters = restored.characters
        state.locations = restored.locations
        state.items = restored.items
    await loop.run_in_executor(executor, save_world, slug, cfg, state, dirs)
    await loop.run_in_executor(
        executor, _delete_chapter_assets, dirs["base"], chapter
    )
    await loop.run_in_executor(executor, delete_unused_portraits, dirs["base"], state)
    await loop.run_in_executor(executor, delete_unused_narration, dirs["base"], state)
    return {"success": True, "message": f"Chapter {chapter_num} deleted"}


def _delete_chapter_assets(base_dir: Path, chapter: Chapter) -> None:
    for version in (chapter, *(other.chapter for other in chapter.other_versions)):
        delete_file(base_dir / "chapters" / version.filename)

    # Most images are in revisions/<id>/, one folder per generated image.
    delete_small_copies(base_dir, f"scene-{chapter.number:04d}-*")
    scenes_dir = base_dir / "media" / "scenes"
    for scene_file in list(scenes_dir.rglob(f"scene-{chapter.number:04d}-*.png")):
        delete_file(scene_file)
        if scene_file.parent.parent.name == "revisions" and not scene_file.exists():
            scene_file.parent.rmdir()
