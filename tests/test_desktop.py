"""The desktop window and the server behind it."""

import asyncio
import gc
import socket
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from unittest.mock import MagicMock

import pytest
import requests
from starlette.applications import Starlette
from starlette.responses import FileResponse, PlainTextResponse
from starlette.routing import Route

from living_storyworld import desktop
from living_storyworld.api import chapters
from living_storyworld.api.chapter_progress import ChapterProgress
from living_storyworld.cli import main


@pytest.fixture
def taken_port():
    """A port on which another program answers nothing."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        yield listener.getsockname()[1]


def test_the_window_never_shows_what_another_program_has_on_the_port(taken_port):
    server, url = desktop.start_server(taken_port)
    try:
        assert url != f"http://127.0.0.1:{taken_port}"
        assert requests.get(f"{url}/api/worlds", timeout=5).status_code == 200
    finally:
        server.stop()


@pytest.mark.parametrize("problem", [None, OSError("The disk is full")])
def test_starting_and_stopping_waits_for_the_server(monkeypatch, problem):
    steps = []

    @asynccontextmanager
    async def lifespan(app):
        if problem:
            raise problem
        steps.append("started")
        yield
        await asyncio.sleep(0.1)
        steps.append("stopped")

    monkeypatch.setattr("living_storyworld.webapp.app", Starlette(lifespan=lifespan))
    if problem:
        began = time.monotonic()
        with pytest.raises(RuntimeError, match="stopped while it was starting"):
            desktop.start_server(0)
        assert time.monotonic() - began < 10
        return
    server, _ = desktop.start_server(0)
    server.stop()
    assert steps == ["started", "stopped"]


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has this loop")
def test_only_known_reports_about_lost_pages_are_left_out(caplog):
    from living_storyworld.server import new_loop

    loop = new_loop()

    def lose_a_page():
        raise OSError(None, "The name is gone", None, 64)

    async def accept_coro():
        lose_a_page()

    async def run():
        loop.call_soon(lose_a_page)
        lost = loop.create_task(accept_coro())
        await asyncio.wait([lost])

    try:
        loop.run_until_complete(run())
        gc.collect()
    finally:
        loop.close()
    reported = [record for record in caplog.records if record.name == "asyncio" and record.levelname == "ERROR"]
    assert len(reported) == 1 and "lose_a_page" in reported[0].getMessage()


def test_a_page_that_hangs_up_early_does_not_stop_the_server(monkeypatch):
    """Windows closed the port for everyone when a connection was given up before it was taken."""

    async def busy(request):
        # Blocks the loop, so the next pages have to wait until their connections are taken.
        hang_up.set()
        gone.wait(5)
        return PlainTextResponse("ready")

    hang_up, gone = threading.Event(), threading.Event()
    monkeypatch.setattr("living_storyworld.webapp.app", Starlette(routes=[Route("/", busy)]))
    server, url = desktop.start_server(0)
    try:
        with ThreadPoolExecutor() as pages:
            first = pages.submit(requests.get, url, timeout=10)
            assert hang_up.wait(5)
            for _ in range(5):
                with socket.create_connection(("127.0.0.1", int(url.rpartition(":")[2]))) as page:
                    ending = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
                    page.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, ending)
            gone.set()
            assert first.result().text == "ready"
        assert requests.get(url, timeout=5).text == "ready"
    finally:
        server.stop()


def test_slow_pages_get_all_of_a_picture(monkeypatch, tmp_path):
    """One of the event loops on Windows drops what doesn't fit in a connection at once."""
    size = 2_000_000
    (tmp_path / "picture.png").write_bytes(bytes(size))
    route = Route("/", lambda request: FileResponse(tmp_path / "picture.png"))
    monkeypatch.setattr("living_storyworld.webapp.app", Starlette(routes=[route]))
    server, url = desktop.start_server(0)

    def load(_):
        with socket.socket() as page:
            page.settimeout(5)
            page.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
            page.connect(("127.0.0.1", int(url.rpartition(":")[2])))
            page.sendall(b"GET / HTTP/1.0\r\n\r\n")
            answer = b""
            while part := page.recv(65536):
                answer += part
                time.sleep(0.0005)
            return len(answer.partition(b"\r\n\r\n")[2])

    try:
        with ThreadPoolExecutor(8) as pages:
            assert set(pages.map(load, range(16))) == {size}
    finally:
        server.stop()


def test_the_web_command_says_that_its_port_is_taken(taken_port, monkeypatch):
    monkeypatch.setattr("webbrowser.open", opened := MagicMock())
    with pytest.raises(SystemExit, match=f"Port {taken_port} is in use"):
        main(["web", "--port", str(taken_port)])
    opened.assert_not_called()


@pytest.mark.parametrize(
    "stage, asks", [("init", True), ("text", True), ("post-processing", True), ("image", False), ("complete", False)]
)
def test_closing_the_window_asks_first_while_a_chapter_is_written(monkeypatch, stage, asks):
    window = MagicMock()
    monkeypatch.setattr(desktop, "start_server", lambda port: (MagicMock(), "http://127.0.0.1:8001"))
    monkeypatch.setattr(desktop, "webview", library := MagicMock())
    library.create_window.return_value = window
    closing = window.events.closing
    with pytest.raises(SystemExit):
        desktop.launch_desktop()
    (handler,) = closing.__iadd__.call_args.args

    job = ChapterProgress("harbor", "job")
    job.latest = {"stage": stage}
    job.finished_at = 1.0 if stage == "complete" else None
    monkeypatch.setitem(chapters.active_jobs, "job", job)
    assert handler() is None
    assert window.confirm_close is asks
