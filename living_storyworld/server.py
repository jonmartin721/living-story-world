"""Runs the web app on this computer."""

import asyncio
import errno
import socket
import sys
from threading import Event, Thread
from typing import Any, Callable, Optional

import uvicorn

HOST = "127.0.0.1"


def listen(port: int) -> socket.socket:
    """Take the port before anything opens a page there. Another program may be using it."""
    return socket.create_server((HOST, port))


if sys.platform == "win32":
    # The usual loop on Windows closes the port for good when a page hangs up before its connection
    # is taken (https://github.com/python/cpython/issues/93821). The other one, SelectorEventLoop,
    # can lose a part of a file that is sent to a slow page.

    def _hung_up(exc: Optional[BaseException]) -> bool:
        name_deleted = 64
        return isinstance(exc, OSError) and exc.winerror in {name_deleted, errno.WSAECONNRESET, errno.WSAENOTCONN}

    class _Proactor(asyncio.IocpProactor):
        def accept(self, listener: socket.socket) -> "asyncio.Future[Any]":
            """Take the next connection that is still there."""

            async def next_connection() -> Any:
                while True:
                    try:
                        return await super(_Proactor, self).accept(listener)
                    except OSError as exc:
                        if not _hung_up(exc):
                            raise

            return asyncio.ensure_future(next_connection())

    def _report(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        # Python takes and ends connections in steps of its own, which nothing else can catch.
        step = f"{context.get('future')} {context.get('message')}"
        own_step = "accept_coro" in step or "_call_connection_lost" in step
        if not (own_step and _hung_up(context.get("exception"))):
            loop.default_exception_handler(context)

    def new_loop() -> asyncio.AbstractEventLoop:
        loop = asyncio.ProactorEventLoop(_Proactor())
        loop.set_exception_handler(_report)
        return loop


class Server(uvicorn.Server):
    """Calls on_start once pages can be opened."""

    _thread: Optional[Thread] = None

    def __init__(self, on_start: Callable[[], object] = lambda: None, *, log_level: str) -> None:
        loop = f"{__name__}:new_loop" if sys.platform == "win32" else "auto"
        super().__init__(
            uvicorn.Config(
                "living_storyworld.webapp:app",
                log_level=log_level,
                loop=loop,
                # A page that follows a chapter never hangs up by itself.
                timeout_graceful_shutdown=3,
            )
        )
        self._on_start = on_start

    async def startup(self, sockets: Optional[list[socket.socket]] = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._on_start()

    def run_in_thread(self, listener: socket.socket) -> None:
        """Start, and come back once pages can be opened."""
        done = Event()
        on_start = self._on_start

        def started() -> None:
            on_start()
            done.set()

        def run() -> None:
            try:
                self.run([listener])
            except SystemExit:
                pass  # It could not start, and has logged why.
            finally:
                done.set()

        self._on_start = started
        self._thread = Thread(target=run, daemon=True)
        self._thread.start()
        if not done.wait(30):
            raise RuntimeError("The server did not start within 30 seconds")
        if not self.started:
            raise RuntimeError("The server stopped while it was starting. The reason is above")

    def stop(self) -> None:
        """Finish what is being sent, and stop."""
        self.should_exit = True
        if self._thread:
            self._thread.join(5)
