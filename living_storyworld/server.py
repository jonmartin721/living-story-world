"""Runs the web app on this computer."""

import socket
from typing import Callable, Optional

import uvicorn

HOST = "127.0.0.1"


def listen(port: int) -> socket.socket:
    """Take the port before anything opens a page there. Another program may be using it."""
    return socket.create_server((HOST, port))


class Server(uvicorn.Server):
    """Calls on_start once pages can be opened."""

    def __init__(self, on_start: Callable[[], object], log_level: str) -> None:
        # The usual loop on Windows closes the port for good when a page hangs up too early
        # (https://github.com/python/cpython/issues/93821).
        loop = "asyncio:SelectorEventLoop"
        super().__init__(uvicorn.Config("living_storyworld.webapp:app", log_level=log_level, loop=loop))
        self._on_start = on_start

    async def startup(self, sockets: Optional[list[socket.socket]] = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._on_start()
