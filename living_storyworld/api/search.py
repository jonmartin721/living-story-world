from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import APIRouter, Query

from .. import storage
from ..search import Hit, search_world

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/search", tags=["search"])

KINDS = ["world", "chapter", "person", "place", "text"]
MOST = 30


@router.get("")
def search(q: str = Query(..., min_length=1, max_length=200)) -> list[dict]:
    """Search all worlds."""
    wanted = " ".join(q.split())
    hits: list[Hit] = []
    for folder in storage.WORLDS_DIR.glob("*/") if wanted else ():
        try:
            hits += search_world(folder.name, wanted)
        except Exception:
            logger.warning("Skipped %s, which can't be read", folder.name, exc_info=True)
    return [asdict(hit) for hit in sorted(hits, key=lambda hit: KINDS.index(hit.kind))[:MOST]]
