"""Runs the web app on this computer."""

import asyncio
import errno
import socket
import sys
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
        if not _hung_up(context.get("exception")):
            loop.default_exception_handler(context)

    def new_loop() -> asyncio.AbstractEventLoop:
        loop = asyncio.ProactorEventLoop(_Proactor())
        loop.set_exception_handler(_report)
        return loop


class Server(uvicorn.Server):
    """Calls on_start once pages can be opened."""

    def __init__(self, on_start: Callable[[], object], log_level: str) -> None:
        loop = f"{__name__}:new_loop" if sys.platform == "win32" else "auto"
        super().__init__(uvicorn.Config("living_storyworld.webapp:app", log_level=log_level, loop=loop))
        self._on_start = on_start

    async def startup(self, sockets: Optional[list[socket.socket]] = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._on_start()
