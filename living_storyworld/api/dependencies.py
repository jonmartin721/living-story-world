"""FastAPI dependencies for common operations."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Optional, Tuple

from fastapi import Depends, HTTPException, Query
from fastapi import Path as PathParam

from ..models import WorldConfig, WorldState
from ..storage import WORLDS_DIR, validate_slug
from ..world import load_world


def _latest(
    latest: Optional[str] = Query(
        None,
        description="The file of the latest chapter on the page, empty for none. If it is another one by now, nothing changes",
    ),
) -> str:
    if latest is None:
        # Pages from before 3.2 don't say.
        raise HTTPException(
            status_code=409, detail="This page is from an older version of the app. Reload it, then try again."
        )
    return latest


Latest = Annotated[Optional[str], Depends(_latest)]

# Thread executor for blocking operations
executor = ThreadPoolExecutor(max_workers=4)


def get_validated_world_slug(
    slug: str = PathParam(..., description="World slug")
) -> Tuple[str, Path]:
    """Validate slug and check world exists.

    Args:
        slug: World slug from path parameter

    Returns:
        Tuple of (validated_slug, world_path)

    Raises:
        HTTPException: 400 if slug is invalid, 404 if world not found
    """
    try:
        validated_slug = validate_slug(slug)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    world_path = WORLDS_DIR / validated_slug
    if not world_path.exists():
        raise HTTPException(status_code=404, detail="World not found")

    return validated_slug, world_path


async def load_world_async(slug: str) -> Tuple[WorldConfig, WorldState, dict]:
    """Async wrapper for load_world.

    Args:
        slug: World slug to load

    Returns:
        Tuple of (config, state, directories)
    """
    return await asyncio.get_event_loop().run_in_executor(executor, load_world, slug)
