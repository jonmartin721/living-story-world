"""Reserve a world for one change at a time."""

from contextlib import contextmanager
from uuid import uuid4

from fastapi import HTTPException

from ..exceptions import describe_error
from ..storage import WorldBusyError, WorldLock

active_world_operations: dict[str, str] = {}
_locks: dict[str, WorldLock] = {}


def check_world_idle(slug: str) -> None:
    operation = active_world_operations.get(slug)
    if operation:
        raise HTTPException(
            status_code=409,
            detail={
                "error": f"An operation is already running for '{slug}'.",
                "job_id": operation,
            },
        )


def reserve_world(slug: str, operation: str) -> None:
    """Keep everyone else, other programs too, from changing a world until release_world."""
    # There is no await between checking and reserving the slot.
    check_world_idle(slug)
    try:
        _locks[slug] = WorldLock(slug)
    except WorldBusyError as exc:
        raise HTTPException(status_code=409, detail=describe_error(exc, "")) from exc
    active_world_operations[slug] = operation


def release_world(slug: str, operation: str) -> None:
    if active_world_operations.get(slug) == operation:
        del active_world_operations[slug]
        if lock := _locks.pop(slug, None):
            lock.release()


@contextmanager
def world_operation(slug: str):
    token = str(uuid4())
    reserve_world(slug, token)
    try:
        yield
    finally:
        release_world(slug, token)
