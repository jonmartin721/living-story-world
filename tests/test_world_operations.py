import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from living_storyworld.api import chapters, images, worlds
from living_storyworld.api.world_operations import active_world_operations, world_operation
from living_storyworld.models import Chapter
from living_storyworld.settings import UserSettings
from living_storyworld.world import load_world, save_world


@pytest.mark.asyncio
async def test_world_reservation_blocks_all_competing_writers(stored_world):
    cfg, _, base = stored_world
    with world_operation(cfg.slug):
        requests = [
            chapters.start_chapter_generation(cfg.slug, chapters.ChapterGenerateRequest()),
            chapters.reroll_chapter(cfg.slug, 1),
            chapters.choose_version(1, chapters.VersionRequest(version=1), (cfg.slug, base)),
            chapters.delete_chapter(1, (cfg.slug, base)),
            worlds.update_world(worlds.WorldUpdateRequest(title="Changed"), (cfg.slug, base)),
            worlds.delete_world((cfg.slug, base)),
            images.generate_image(images.ImageGenerateRequest(chapter=1), (cfg.slug, base)),
        ]
        results = await asyncio.gather(*requests, return_exceptions=True)
    assert all(isinstance(result, HTTPException) and result.status_code == 409 for result in results)
    assert cfg.slug not in active_world_operations
    assert load_world(cfg.slug)[0].title == "Harbor"


@pytest.mark.asyncio
async def test_generation_reservation_survives_disconnect_and_releases_after_failure(
    stored_world,
):
    cfg, _, _ = stored_world
    entered, release = asyncio.Event(), asyncio.Event()

    async def job(*args, **kwargs):
        entered.set()
        await release.wait()

    with patch.object(chapters, "run_chapter_job", side_effect=job):
        response = await chapters.start_chapter_generation(cfg.slug, chapters.ChapterGenerateRequest())
        await entered.wait()
        # Simulate the SSE consumer leaving; generation must still own its slot.
        stream = await chapters.stream_chapter_progress(cfg.slug, response["job_id"])
        await anext(stream.body_iterator)
        await stream.body_iterator.aclose()
        assert chapters.active_jobs[response["job_id"]].snapshot()["status"] == "running"
        with pytest.raises(HTTPException):
            await chapters.start_chapter_generation(cfg.slug, chapters.ChapterGenerateRequest())
        release.set()
        await asyncio.sleep(0)
    assert cfg.slug not in active_world_operations
    with patch.object(chapters, "run_chapter_job", new=AsyncMock(side_effect=RuntimeError("failed"))):
        active_world_operations[cfg.slug] = "failed-job"
        with pytest.raises(RuntimeError):
            await chapters._run_job_with_cleanup(
                cfg.slug,
                chapters.ChapterGenerateRequest(),
                asyncio.Queue(),
                "failed-job",
                settings=UserSettings(),
            )
    assert cfg.slug not in active_world_operations


@pytest.mark.asyncio
async def test_a_model_override_remembers_its_provider_until_the_model_changes(stored_world, monkeypatch):
    cfg, _, base = stored_world
    settings = UserSettings(text_provider="ollama")
    monkeypatch.setattr(worlds, "load_user_settings", lambda: settings)

    async def save(**changes):
        await worlds.update_world(worlds.WorldUpdateRequest(**changes), (cfg.slug, base))
        saved = load_world(cfg.slug)[0]
        return saved.text_model, saved.text_provider

    assert await save(text_model="story-model") == ("story-model", "ollama")
    settings.text_provider = "openrouter"
    assert await save(title="Renamed", text_model="story-model") == ("story-model", "ollama")
    assert await save(text_model="gpt-oss") == ("gpt-oss", "openrouter")
    assert await save(text_model="") == ("", "")


@pytest.mark.asyncio
async def test_deleting_a_chapter_removes_every_image_made_for_it(stored_world):
    cfg, state, base = stored_world
    state.chapters = [Chapter(number=n, title=f"Chapter {n}", filename=f"chapter-000{n}.md") for n in (1, 2)]
    state.chapters[0].scene_filename = "revisions/a/scene-0001-x.png"
    save_world(cfg.slug, cfg, state)
    scenes = base / "media" / "scenes"
    kept = scenes / "revisions" / "a" / "scene-0001-x.png"
    removed = [
        scenes / "scene-0002-old.png",
        scenes / "revisions" / "b" / "scene-0002-x.png",
        scenes / "revisions" / "c" / "scene-0002-y.png",
    ]
    for path in (kept, *removed):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"png")
    (scenes / "revisions" / "c" / "Thumbs.db").write_bytes(b"")
    (base / "chapters" / "chapter-0001.md").write_text("Rain")
    state.chapters[1].filename = "Chapter-0001.md"  # The same file on Windows and macOS
    save_world(cfg.slug, cfg, state)
    await chapters.delete_chapter(2, (cfg.slug, base))
    assert (base / "chapters" / "chapter-0001.md").exists()
    assert [path for path in scenes.rglob("*.png")] == [kept]
    assert sorted(path.name for path in (scenes / "revisions").iterdir()) == ["a", "c"]


@pytest.mark.asyncio
async def test_job_can_be_reconnected_and_read_by_multiple_clients(stored_world):
    from living_storyworld.api.chapter_progress import ChapterProgress

    cfg, _, _ = stored_world
    job = ChapterProgress(cfg.slug, "recover")
    chapters.active_jobs[job.job_id] = job
    active_world_operations[cfg.slug] = job.job_id
    first = await chapters.stream_chapter_progress(cfg.slug, job.job_id)
    assert "progress" in await anext(first.body_iterator)
    await first.body_iterator.aclose()
    assert (await chapters.current_chapter_job(cfg.slug))["job_id"] == job.job_id
    assert (await chapters.chapter_job_status(cfg.slug, job.job_id))["status"] == "running"
    with pytest.raises(HTTPException) as wrong_world:
        await chapters.chapter_job_status("other-world", job.job_id)
    assert wrong_world.value.status_code == 404
    await job.put({"stage": "complete", "chapter": {"title": "Saved"}})
    for _ in range(2):
        stream = await chapters.stream_chapter_progress(cfg.slug, job.job_id)
        events = [event async for event in stream.body_iterator]
        assert len(events) == 1 and '"title": "Saved"' in events[0]
    assert (await chapters.chapter_job_status(cfg.slug, job.job_id))["status"] == "complete"
    assert await chapters.current_chapter_job(cfg.slug) is None


@pytest.mark.asyncio
async def test_readers_get_the_text_as_it_grows_and_can_join_late(stored_world):
    from living_storyworld.api.chapter_progress import ChapterProgress

    cfg, _, _ = stored_world
    job = ChapterProgress(cfg.slug, "live")
    chapters.active_jobs[job.job_id] = job
    stream = (await chapters.stream_chapter_progress(cfg.slug, job.job_id)).body_iterator

    async def write(text):
        await job.put({"stage": "text", "percent": 10, "message": "Writing", "text": text})
        progress = await anext(stream)
        assert progress.startswith("event: progress") and "text" not in progress.replace('"stage": "text"', "")
        return json.loads((await anext(stream)).split("data: ")[1])

    await anext(stream)
    assert await write("The ") == {"text": "The ", "append": True}
    assert await write("The tide") == {"text": "tide", "append": True}
    assert await write("A new start") == {"text": "A new start", "append": False}
    late = (await chapters.stream_chapter_progress(cfg.slug, job.job_id)).body_iterator
    await anext(late)
    assert '"A new start"' in await anext(late)
    assert (await chapters.chapter_job_status(cfg.slug, job.job_id))["text"] == "A new start"

    await chapters.stop_chapter_job(cfg.slug, job.job_id)
    assert job.stop.is_set()
    await job.put({"stage": "stopped"})
    assert await anext(stream) == "event: stopped\ndata: {}\n\n"
    assert (await chapters.chapter_job_status(cfg.slug, job.job_id))["status"] == "stopped"


@pytest.mark.asyncio
async def test_finished_job_retention_is_bounded_without_expiring_running_jobs(stored_world, monkeypatch):
    from living_storyworld.api.chapter_progress import ChapterProgress

    cfg, _, _ = stored_world
    running = ChapterProgress(cfg.slug, "running")
    chapters.active_jobs["running"] = running
    for number in range(chapters._MAX_FINISHED_JOBS + 1):
        job = ChapterProgress(cfg.slug, str(number))
        await job.put({"stage": "error", "error": "Failed"})
        chapters.active_jobs[job.job_id] = job
    chapters._prune_jobs()
    assert len(chapters.active_jobs) == chapters._MAX_FINISHED_JOBS + 1
    latest = max(job.finished_at or 0 for job in chapters.active_jobs.values())
    monkeypatch.setattr(chapters.time, "monotonic", lambda: latest + chapters._JOB_TTL + 1)
    chapters._prune_jobs()
    assert chapters.active_jobs == {"running": running}
