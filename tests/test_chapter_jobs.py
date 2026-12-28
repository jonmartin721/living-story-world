import asyncio
import json
import threading
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from living_storyworld.api import chapters
from living_storyworld.api.chapter_progress import ChapterProgress
from living_storyworld.api.chapters import ChapterGenerateRequest, ChapterRewriteRequest
from living_storyworld.chapter_jobs import run_chapter_job
from living_storyworld.exceptions import LivingStoryworldError
from living_storyworld.models import (
    Chapter,
    ChapterNotes,
    Character,
    Choice,
    GeneratedChapterDraft,
    WorldConfig,
    WorldState,
)
from living_storyworld.narration import narration_dir
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.providers.text import TextGenerationResult
from living_storyworld.settings import UserSettings
from living_storyworld.world import load_world, save_world


async def _run_reroll(cfg, state, base, *, target=None, failing_save=False):
    save_world(cfg.slug, cfg, state)
    observed = []

    def draft(base_dir, config, context, **kwargs):
        observed.append(context.to_dict())
        return GeneratedChapterDraft(markdown="# New\nNew story", title="New")

    notes = ChapterNotes(
        summary="New summary",
        characters=[{"name": "Newcomer"}],
        choices=[Choice(id="new", text="New option")],
    )

    queue = asyncio.Queue()
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", side_effect=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=notes),
        patch(
            "living_storyworld.chapter_jobs.save_world",
            side_effect=OSError("disk error") if failing_save else save_world,
        ),
    ):
        await run_chapter_job(
            cfg.slug,
            chapters.ChapterRewriteRequest(no_images=True) if target else ChapterGenerateRequest(no_images=True),
            queue,
            "test",
            None,
            settings=UserSettings(),
            chapter_num=target,
        )
    updates = []
    while not queue.empty():
        updates.append(queue.get_nowait())
    return observed, updates[-1]


@pytest.mark.asyncio
async def test_reroll_restores_context_and_persists_matching_content(stored_world):
    cfg, state, base = stored_world
    first = Chapter(number=1, title="First", filename="chapter-0001.md", summary="Prior events")
    old = Chapter(
        number=2,
        title="Old",
        filename="chapter-0002.md",
        summary="Must not leak",
        selected_choice_id="old",
        entity_context={"characters": {}, "locations": {}, "items": {}},
    )
    state.chapters = [first, old]
    state.next_chapter = 3
    state.characters["discarded"] = Character(id="discarded", name="Discarded")
    original = base / "chapters" / old.filename
    original.write_text("# Old\nOld story", encoding="utf-8")
    observed, final = await _run_reroll(cfg, state, base, target=2)
    assert observed[0]["next_chapter"] == 2
    assert [chapter["number"] for chapter in observed[0]["chapters"]] == [1]
    assert observed[0]["characters"] == {}
    _, saved, _ = load_world(cfg.slug)
    assert final["stage"] == "complete"
    assert saved.next_chapter == 3
    chapter = saved.chapters[-1]
    assert final["chapter"]["filename"] == chapter.filename
    assert chapter.filename != old.filename
    assert (base / "chapters" / chapter.filename).read_text(encoding="utf-8") == "# New\nNew story"
    assert original.read_text(encoding="utf-8") == "# Old\nOld story"
    assert chapter.selected_choice_id is None
    assert chapter.summary == "New summary"
    assert set(saved.characters) == {"newcomer"}


@pytest.mark.asyncio
async def test_failed_reroll_save_keeps_previous_readable_revision(stored_world):
    cfg, state, base = stored_world
    old = Chapter(number=1, title="Old", filename="chapter-0001.md")
    state.chapters = [old]
    state.next_chapter = 2
    path = base / "chapters" / old.filename
    path.write_text("# Original", encoding="utf-8")
    _, final = await _run_reroll(cfg, state, base, target=1, failing_save=True)
    assert final["stage"] == "error"
    _, saved, _ = load_world(cfg.slug)
    assert saved.chapters[-1].filename == old.filename
    assert path.read_text(encoding="utf-8") == "# Original"


@pytest.mark.asyncio
async def test_rewriting_a_chapter_deletes_its_recordings(stored_world):
    cfg, state, base = stored_world
    state.chapters = [Chapter(number=number, title="Old", filename=f"chapter-000{number}.md") for number in (1, 2)]
    folders = [narration_dir(base, chapter.filename) for chapter in state.chapters]
    for folder in folders:
        folder.mkdir(parents=True)
    await _run_reroll(cfg, state, base, target=2)
    assert [folder.exists() for folder in folders] == [True, False]


@pytest.mark.asyncio
async def test_historical_reroll_does_not_generate_or_change_state(stored_world):
    cfg, state, base = stored_world
    state.chapters = [Chapter(number=n, title=f"Chapter {n}", filename=f"{n}.md") for n in (1, 2)]
    state.next_chapter = 3
    observed, final = await _run_reroll(cfg, state, base, target=1)
    assert not observed
    assert final["stage"] == "error"
    assert len(load_world(cfg.slug)[1].chapters) == 2


@pytest.mark.asyncio
async def test_story_waits_for_a_choice_instead_of_picking_one(stored_world):
    cfg, state, base = stored_world
    cfg.enable_choices = True
    state.chapters = [Chapter(number=1, title="One", filename="1.md", choices=[Choice(id="a", text="Go")])]
    state.next_chapter = 2
    observed, final = await _run_reroll(cfg, state, base)
    assert not observed
    assert final["stage"] == "error" and "Choose what happens next" in final["error"]
    assert load_world(cfg.slug)[1].chapters[0].selected_choice_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure, reason",
    [
        (RuntimeError("ComfyUI is not running."), "ComfyUI is not running."),
        (KeyError("images"), "Something went wrong while drawing it."),
    ],
)
async def test_failed_illustration_keeps_the_chapter_and_says_why(stored_world, failure, reason):
    from living_storyworld.exceptions import handle_api_error

    cfg, _, base = stored_world
    error = handle_api_error(failure, "ComfyUI") if isinstance(failure, RuntimeError) else failure
    draft = GeneratedChapterDraft(markdown="# New\nNew story", title="New")
    queue = asyncio.Queue()
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary", image_prompt="Harbor")),
        patch("living_storyworld.chapter_jobs.illustrate", side_effect=error),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(), queue, "job", None, settings=UserSettings(image_provider="comfyui"))
    final = _drain_queue(queue)[-1]
    assert final["stage"] == "complete"
    assert final["chapter"]["warning"] == f"Chapter 1 is saved, but its picture failed. {reason}"
    saved = load_world(cfg.slug)[1].chapters
    assert [chapter.title for chapter in saved] == ["New"]
    assert (base / "chapters" / saved[0].filename).read_text(encoding="utf-8") == "# New\nNew story"


@pytest.mark.asyncio
async def test_writing_errors_reach_the_reader(stored_world):
    from living_storyworld.exceptions import AuthenticationError

    cfg, _, _ = stored_world
    for error, expected in (
        (AuthenticationError("OpenAI"), "API key invalid or missing for OpenAI. Check your OpenAI API key in Settings."),
        (KeyError("secret detail"), "Something went wrong while writing. The log has the details."),
    ):
        queue = asyncio.Queue()
        with patch("living_storyworld.chapter_jobs.write_chapter", side_effect=error):
            await run_chapter_job(cfg.slug, ChapterGenerateRequest(no_images=True), queue, "job", None, settings=UserSettings())
        assert _drain_queue(queue)[-1]["error"].startswith(expected)


@pytest.mark.asyncio
async def test_a_chapter_stays_with_the_services_it_began_with(stored_world, monkeypatch):
    """A story written on this computer must not go anywhere else because Settings changed halfway."""
    saved = UserSettings(text_provider="local", default_text_model="mine", image_provider="comfyui")
    asked = []

    def service(kind):
        def create(name, api_key=None, settings=None):
            def generate(messages=None, *, model, schema=None, output_path=None, **options):
                nonlocal saved
                asked.append((kind, name, settings.text_provider, model))
                saved = UserSettings(text_provider="openai", default_text_model="gpt-5", image_provider="openai")
                if output_path:
                    output_path.write_bytes(b"image")
                    return ImageGenerationResult(output_path, name, model, None)
                notes = json.dumps({"summary": "It rains.", "image_prompt": "Rain."})
                return TextGenerationResult(notes if schema else "# The Gate\n\nIt rains.", name, model, None)

            provider = MagicMock(takes_references=False)
            provider.generate.side_effect = generate
            provider.context_for.return_value = 8192
            return provider

        return create

    monkeypatch.setattr("living_storyworld.generator.load_user_settings", lambda: saved)
    monkeypatch.setattr("living_storyworld.generator.get_text_provider", service("text"))
    monkeypatch.setattr("living_storyworld.image.get_image_provider", service("picture"))
    queue = asyncio.Queue()
    await run_chapter_job(stored_world[0].slug, ChapterGenerateRequest(), queue, "job", None, settings=saved)
    assert "warning" not in _drain_queue(queue)[-1]["chapter"]
    text, picture = ("text", "local", "local", "mine"), ("picture", "comfyui", "local", "workflow")
    assert asked == [text, text, text, picture]


@pytest.mark.asyncio
async def test_a_warning_from_the_writing_reaches_the_reader(stored_world):
    cfg, _, _ = stored_world
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New", warning="The model forgets.")
    queue = asyncio.Queue()
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary")),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(no_images=True), queue, "job", None, settings=UserSettings())
    assert _drain_queue(queue)[-1]["chapter"]["warning"] == "The model forgets."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result, warning",
    [
        (LivingStoryworldError("The reply was not usable"), "it has no summary or choices. The reply was not usable."),
        (KeyError("unexpected"), "it has no summary or choices."),
        (ChapterNotes(summary="Bryn arrives."), "it has no choices."),
    ],
)
async def test_a_chapter_is_saved_when_its_notes_are_not_complete(stored_world, result, warning):
    cfg, state, dirs = load_world(stored_world[0].slug)
    cfg.enable_choices = True
    save_world(cfg.slug, cfg, state, dirs)
    queue = asyncio.Queue()
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", side_effect=[result]),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(), queue, "job", None, settings=UserSettings())
    final = _drain_queue(queue)[-1]
    assert final["chapter"]["warning"] == f"Chapter 1 is saved, but {warning}"
    assert load_world(cfg.slug)[1].chapters[-1].title == "New"


@pytest.mark.asyncio
@pytest.mark.parametrize("function", ["generator.write_text", "chapter_jobs.save_world"])
async def test_a_chapter_that_could_not_be_saved_is_not_lost(stored_world, function):
    cfg, _, base = stored_world
    queue = asyncio.Queue()
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary")),
        patch(f"living_storyworld.{function}", side_effect=OSError(28, "No space left on device")),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(no_images=True), queue, "job", None, settings=UserSettings())
    last = _drain_queue(queue)[-1]
    assert last["unsaved"] == "# New\n\nNew story"
    reason = "Chapter 1 could not be saved: No space left on device."
    for file in (base / "chapters").iterdir():
        assert file.read_text(encoding="utf-8") == last["unsaved"]
        reason += f" Its text is in {file}."
    assert last["error"] == reason


async def _events(slug, job_id):
    """What a page that follows the job gets, as (event, data)."""
    stream = await chapters.stream_chapter_progress(slug, job_id)
    sent = [event async for event in stream.body_iterator]
    return [(name.removeprefix("event: "), json.loads(data.removeprefix("data: "))) for name, data in map(str.splitlines, map(str.strip, sent))]


@pytest.mark.asyncio
async def test_the_page_gets_the_text_of_a_chapter_that_could_not_be_saved(stored_world):
    slug = stored_world[0].slug
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes()),
        patch("living_storyworld.generator.write_text", side_effect=OSError(28, "No space left on device")),
    ):
        job_id = (await chapters.start_chapter_generation(slug, ChapterGenerateRequest(no_images=True)))["job_id"]
        name, failure = (await _events(slug, job_id))[-1]
    assert (name, failure["unsaved"]) == ("error", draft.markdown) and "No space left" in failure["error"]
    # A page that was opened later asks for the job instead.
    assert (await chapters.chapter_job_status(slug, job_id))["unsaved"] == draft.markdown


@pytest.mark.asyncio
async def test_the_services_are_those_of_when_the_chapter_was_started(stored_world, monkeypatch):
    used = []

    async def run(*args, settings, **options):
        used.append(settings.text_provider)

    monkeypatch.setattr(chapters, "run_chapter_job", run)
    monkeypatch.setattr(chapters, "load_user_settings", lambda: UserSettings(text_provider="local"))
    await chapters.start_chapter_generation(stored_world[0].slug, ChapterGenerateRequest())
    monkeypatch.setattr(chapters, "load_user_settings", lambda: UserSettings(text_provider="gemini"))
    await asyncio.sleep(0.01)
    assert used == ["local"]


@pytest.mark.asyncio
async def test_a_chapter_only_goes_to_the_services_it_was_asked_for_with(stored_world, monkeypatch):
    run = AsyncMock()
    monkeypatch.setattr(chapters, "run_chapter_job", run)
    settings = UserSettings(text_provider="local", local_base_url="http://desk:8080/v1", image_provider="openai")
    monkeypatch.setattr(chapters, "load_user_settings", lambda: settings)
    now = {"text_provider": "local", "text_address": "http://desk:8080/v1", "image_provider": "openai", "image_address": ""}
    slug = stored_world[0].slug
    for other in ({"text_provider": "gemini"}, {"text_address": "http://attic:8080/v1"}, {"image_provider": "none"}):
        with pytest.raises(HTTPException) as refused:
            await chapters.start_chapter_generation(slug, ChapterGenerateRequest(services={**now, **other}))
        assert refused.value.status_code == 409 and refused.value.detail["services"] == now
    without_picture = {**now, "image_provider": "none"}
    with pytest.raises(HTTPException) as refused:
        await chapters.reroll_chapter(slug, 1, ChapterRewriteRequest(services=now, no_images=True))
    assert refused.value.detail["services"] == without_picture
    await chapters.reroll_chapter(slug, 1, ChapterRewriteRequest(services=without_picture, no_images=True))
    await asyncio.sleep(0.01)
    run.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_chapter_is_no_longer_discarded_once_it_is_being_saved(stored_world):
    slug = stored_world[0].slug
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")
    saving, go_on = threading.Event(), threading.Event()

    def slow_disk(*args):
        saving.set()
        go_on.wait(20)
        save_world(*args)

    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes()),
        patch("living_storyworld.chapter_jobs.save_world", side_effect=slow_disk),
    ):
        job_id = (await chapters.start_chapter_generation(slug, ChapterGenerateRequest(no_images=True)))["job_id"]
        try:
            await asyncio.to_thread(saving.wait, 20)
            assert (await chapters.chapter_job_status(slug, job_id))["progress"]["stage"] == "saving"
            with pytest.raises(HTTPException) as refused:
                await chapters.stop_chapter_job(slug, job_id)
            assert refused.value.status_code == 409 and "already saved" in refused.value.detail
            await chapters.stop_chapter_job(slug, job_id, chapters.StopRequest(keep=True))
        finally:
            go_on.set()
        assert (await _events(slug, job_id))[-1][0] == "complete"
    assert load_world(slug)[1].chapters[-1].title == "New"


@pytest.mark.asyncio
async def test_a_page_that_stopped_listening_does_not_hold_up_the_chapter(monkeypatch):
    async def nothing_new(waiting, timeout):
        waiting.close()
        raise asyncio.TimeoutError

    job = ChapterProgress("harbor", "job")
    page = job.updates()
    assert await anext(page)
    with monkeypatch.context() as patched:
        patched.setattr("living_storyworld.api.chapter_progress.asyncio.wait_for", nothing_new)
        assert await anext(page) is None
    await asyncio.wait_for(job.put({"stage": "text"}), 1)


@pytest.mark.asyncio
async def test_a_stop_just_before_saving_discards_the_chapter(stored_world):
    cfg, _, base = stored_world
    job = ChapterProgress(cfg.slug, "job")
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")

    def last_notes(*args, **options):
        job.stop.set()
        return ChapterNotes()

    async def unwatched(queue, work, *args):
        return await work

    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs._report", side_effect=unwatched),
        patch("living_storyworld.chapter_jobs.take_notes", side_effect=last_notes),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(no_images=True), job, "job", None, settings=UserSettings(), stop=job.stop)
    assert job.latest["stage"] == "stopped"
    assert not list((base / "chapters").iterdir())


@pytest.mark.asyncio
async def test_stopped_calls_do_not_hold_up_other_jobs(stored_world):
    from concurrent.futures import ThreadPoolExecutor

    cfg, _, _ = stored_world
    answered = threading.Event()
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")

    def slow_model(*args, **kwargs):
        answered.wait(20)

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        with patch("living_storyworld.chapter_jobs.write_chapter", side_effect=slow_model):
            for _ in range(3):
                job = ChapterProgress(cfg.slug, "job")
                running = asyncio.create_task(
                    run_chapter_job(cfg.slug, ChapterGenerateRequest(), job, "job", pool, settings=UserSettings(), stop=job.stop)
                )
                while job.latest["stage"] != "text":
                    await asyncio.sleep(0.01)
                job.stop.set()
                await asyncio.wait_for(running, 5)
        job = ChapterProgress(cfg.slug, "job")
        with (
            patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
            patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary")),
        ):
            await asyncio.wait_for(
                run_chapter_job(cfg.slug, ChapterGenerateRequest(no_images=True), job, "job", pool, settings=UserSettings(), stop=job.stop), 5
            )
        assert job.latest["stage"] == "complete"
    finally:
        answered.set()
        pool.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["text", "post-processing", "image"])
async def test_stop_discards_the_chapter_until_it_is_saved(stored_world, stage):
    import time

    from living_storyworld.exceptions import GenerationStopped

    cfg, _, base = stored_world
    job = ChapterProgress(cfg.slug, "job")
    released = threading.Event()
    draft = GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")
    results = {"text": draft, "post-processing": ChapterNotes(summary="Summary", image_prompt="Harbor"), "image": None}

    def run(name):
        def work(*args, on_text=None, **kwargs):
            if name == stage:
                job.stop.set()
                try:
                    if on_text:
                        on_text("More")
                except GenerationStopped:
                    released.set()
                    raise
                time.sleep(0.2)
            return results[name]

        return work

    with (
        patch("living_storyworld.chapter_jobs.write_chapter", side_effect=run("text")),
        patch("living_storyworld.chapter_jobs.take_notes", side_effect=run("post-processing")),
        patch("living_storyworld.chapter_jobs.illustrate", side_effect=run("image")),
    ):
        settings = UserSettings(image_provider="comfyui")
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(), job, "job", None, settings=settings, stop=job.stop)
    saved = load_world(cfg.slug)[1].chapters
    if stage == "image":
        assert job.latest["stage"] == "complete" and "warning" not in job.latest["chapter"]
        assert [chapter.title for chapter in saved] == ["New"]
    else:
        assert job.latest["stage"] == "stopped"
        assert saved == [] and not list((base / "chapters").iterdir())
        assert released.wait(1)


@pytest.mark.asyncio
async def test_progress_follows_the_words_written(stored_world):
    import time

    cfg, _, _ = stored_world
    queue = asyncio.Queue()

    def write(base_dir, cfg, state, *, on_text, **options):
        for text in (None, "", "word " * 250, "word " * 600):
            seen, deadline = queue.qsize(), time.monotonic() + 20
            if text is not None:
                on_text(text)
            while queue.qsize() == seen and time.monotonic() < deadline:
                time.sleep(0.01)
        return GeneratedChapterDraft(markdown="# New\n\nNew story", title="New")

    with (
        patch("living_storyworld.chapter_jobs.write_chapter", side_effect=write),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary")),
    ):
        await run_chapter_job(cfg.slug, ChapterGenerateRequest(chapter_length="short"), queue, "job", None, settings=UserSettings())
    writing = [(update["percent"], update["message"]) for update in _drain_queue(queue) if update["stage"] == "text"]
    assert writing[0] == (5, "Waiting for the model... 0s")
    assert (5, "Planning the chapter... 0s") in writing
    assert writing[-2:] == [(42, "250 words"), (80, "600 words")]


def _drain_queue(queue: asyncio.Queue) -> list[dict]:
    updates = []
    while not queue.empty():
        updates.append(queue.get_nowait())
    return updates


async def _run_job(queue: asyncio.Queue, base_dir: Path, state: WorldState, chapter_num=None):
    cfg = WorldConfig(
        title="Harbor",
        slug="harbor",
        theme="Test theme",
        text_model="gpt-4o-mini",
        image_model="flux-schnell",
    )
    dirs = {"base": base_dir}

    draft = GeneratedChapterDraft(markdown="# Harbor\n\nStory content", title="Harbor", text_model_used="gpt-4o-mini")
    notes = ChapterNotes(
        summary="A summary",
        image_prompt="A harbor at dusk",
        choices=[Choice(id="c1", text="Stay", description="Stay put")],
    )

    with (
        patch("living_storyworld.chapter_jobs.load_world", return_value=(cfg, state, dirs)),
        patch("living_storyworld.chapter_jobs.save_world") as mock_save,
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=notes),
    ):
        await run_chapter_job(
            "harbor",
            chapters.ChapterRewriteRequest(no_images=True) if chapter_num else ChapterGenerateRequest(no_images=True),
            queue,
            "job-1",
            None,
            settings=UserSettings(),
            chapter_num=chapter_num,
        )

    return _drain_queue(queue), mock_save


def test_reroll_publishes_new_revision_and_preserves_previous_text(tmp_path):
    base_dir = tmp_path / "world"
    chapters_dir = base_dir / "chapters"
    scenes_dir = base_dir / "media" / "scenes"
    chapters_dir.mkdir(parents=True)
    scenes_dir.mkdir(parents=True)
    original = chapters_dir / "chapter-0001.md"
    original.write_text("# Old\n\nOld content", encoding="utf-8")
    preserved_scene = scenes_dir / "scene-0001-old.png"
    preserved_scene.write_text("png", encoding="utf-8")

    state = WorldState(
        next_chapter=2,
        chapters=[
            Chapter(
                number=1,
                title="Old",
                filename="chapter-0001.md",
                summary="Old summary",
                scene_prompt="Old scene",
                selected_choice_id="c1",
                image_model_used="flux-dev",
            )
        ],
    )

    queue: asyncio.Queue = asyncio.Queue()
    updates, _ = asyncio.run(_run_job(queue, base_dir, state, chapter_num=1))
    complete = updates[-1]

    assert complete["stage"] == "complete"
    assert original.read_text(encoding="utf-8") == "# Old\n\nOld content"
    assert (chapters_dir / complete["chapter"]["filename"]).read_text(encoding="utf-8") == "# Harbor\n\nStory content"
    assert not (chapters_dir / "chapter-0002.md").exists()
    assert complete["chapter"]["scene"] == "/worlds/harbor/media/scenes/scene-0001-old.png"
    assert complete["chapter"]["selected_choice_id"] is None


def test_create_and_reroll_emit_same_chapter_shape(tmp_path):
    base_dir = tmp_path / "world"
    (base_dir / "chapters").mkdir(parents=True)

    create_state = WorldState()
    reroll_state = WorldState(
        next_chapter=2,
        chapters=[Chapter(number=1, title="Old", filename="chapter-0001.md")],
    )
    (base_dir / "chapters" / "chapter-0001.md").write_text("old", encoding="utf-8")

    create_updates, create_save = asyncio.run(_run_job(asyncio.Queue(), base_dir, create_state))
    reroll_updates, reroll_save = asyncio.run(_run_job(asyncio.Queue(), base_dir, reroll_state, chapter_num=1))

    create_payload = create_updates[-1]["chapter"]
    reroll_payload = reroll_updates[-1]["chapter"]

    assert set(create_payload.keys()) == set(reroll_payload.keys())
    assert create_save.called
    assert reroll_save.called


@pytest.mark.asyncio
@pytest.mark.parametrize("failing_save", [False, True])
async def test_image_revision_is_published_only_with_saved_chapter(stored_world, failing_save):
    from living_storyworld.generator import find_chapter_scene_path
    from living_storyworld.image import illustrate

    cfg, state, base = stored_world
    old = Chapter(number=1, title="Old", filename="chapter-0001.md")
    state.chapters = [old]
    state.next_chapter = 2
    (base / "chapters" / old.filename).write_text("Old story")
    legacy = base / "media/scenes/scene-0001-old.png"
    legacy.write_bytes(b"old")
    save_world(cfg.slug, cfg, state)
    provider = MagicMock(takes_references=False)

    def image(**kwargs):
        path = kwargs["output_path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"new")
        return ImageGenerationResult(path, "horde", "community-model", 0.0)

    provider.generate.side_effect = image
    draft = GeneratedChapterDraft(markdown="# New\nNew story", title="New")
    queue = asyncio.Queue()
    with (
        patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
        patch("living_storyworld.chapter_jobs.take_notes", return_value=ChapterNotes(summary="Summary", image_prompt="Harbor")),
        patch(
            "living_storyworld.chapter_jobs.save_world",
            side_effect=OSError("disk error") if failing_save else save_world,
        ),
        patch("living_storyworld.image.get_image_provider", return_value=provider),
        patch("living_storyworld.chapter_jobs.illustrate", wraps=illustrate),
    ):
        settings = UserSettings(image_provider="horde")
        request = chapters.ChapterRewriteRequest()
        await run_chapter_job(cfg.slug, request, queue, "image-job", None, settings=settings, chapter_num=1)
    final = _drain_queue(queue)[-1]
    saved = load_world(cfg.slug)[1].chapters[0]
    scene = find_chapter_scene_path(base, cfg.slug, saved)
    assert bool(list((base / "media/scenes").glob("revisions/*/*.png"))) is not failing_save
    if failing_save:
        assert final["stage"] == "error"
        assert saved.filename == old.filename
        assert scene.endswith("scene-0001-old.png")
    else:
        assert final["stage"] == "complete"
        assert saved.image_model_used == "community-model"
        assert saved.scene_filename.startswith("revisions/")
        assert scene == final["chapter"]["scene"]
        assert scene.endswith(saved.scene_filename)
