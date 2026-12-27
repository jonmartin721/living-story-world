import asyncio
import time
from contextlib import suppress

from ..chapter_jobs import StopSignal

FINISHED_STAGES = {"complete", "error", "stopped"}


class ChapterProgress:
    """Keep the latest update so disconnected readers can resume independently."""

    def __init__(self, slug: str, job_id: str):
        self.slug = slug
        self.job_id = job_id
        self.latest: dict = {"stage": "init", "percent": 0, "message": "Starting..."}
        self.number: int | None = None
        self.text = ""
        self.stop = StopSignal()
        self.version = 1
        self.finished_at: float | None = None
        self.changed = asyncio.Condition()

    async def put(self, update: dict) -> None:
        async with self.changed:
            if self.finished_at is not None:
                return
            self.text = update.get("text", self.text)
            self.number = update.get("number", self.number)
            self.latest = {**{key: value for key, value in update.items() if key != "text"}, "number": self.number}
            self.version += 1
            if update["stage"] in FINISHED_STAGES:
                self.finished_at = time.monotonic()
            self.changed.notify_all()

    def snapshot(self) -> dict:
        stage = self.latest["stage"]
        return {
            "job_id": self.job_id,
            "status": stage if stage in FINISHED_STAGES else "running",
            "progress": self.latest if self.finished_at is None else None,
            "text": self.text if self.finished_at is None else "",
            "chapter": self.latest.get("chapter"),
            "error": self.latest.get("error"),
            "unsaved": self.latest.get("unsaved"),
        }

    async def updates(self):
        """Yield each change for one reader: progress, and the chapter's text as it grows."""
        version, sent = 0, ""
        while True:
            async with self.changed:
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.changed.wait_for(lambda: version != self.version), 15)
                is_new = version != self.version
                version, update, text = self.version, self.latest, self.text
            # A reader who is slow to take this must not hold up the others.
            if not is_new:
                yield None
                continue
            yield update
            if update["stage"] in FINISHED_STAGES:
                return
            if text != sent:
                append = text.startswith(sent)
                yield {"stage": "draft", "text": text[len(sent):] if append else text, "append": append}
                sent = text
