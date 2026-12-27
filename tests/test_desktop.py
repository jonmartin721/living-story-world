"""The desktop window and the server behind it."""

import socket
import struct
import sys
from unittest.mock import MagicMock

import pytest
import requests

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
        server.should_exit = True


def test_a_page_that_hangs_up_early_does_not_stop_the_server():
    """Windows closed the port for everyone when a connection was given up before it was taken."""
    server, url = desktop.start_server(0)
    port = int(url.rpartition(":")[2])
    try:
        for _ in range(2000):
            with socket.socket() as page:
                page.setblocking(False)
                page.connect_ex(("127.0.0.1", port))
                page.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
        assert requests.get(f"{url}/api/health", timeout=5).status_code == 200
    finally:
        server.should_exit = True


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
