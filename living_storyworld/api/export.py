from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..book import FORMATS, book_cover, export_book, file_name, read_book, read_chapters
from ..exceptions import LivingStoryworldError, describe_error
from ..world import load_world
from .dependencies import get_validated_world_slug

router = APIRouter(prefix="/api/worlds/{slug}/export", tags=["export"])

CoverChapter = Query(None, ge=1, description="Take the cover from this chapter's illustration instead of the latest one")


@router.get("", status_code=204)
def check_export(world: tuple[str, Path] = Depends(get_validated_world_slug)) -> None:
    """Answers with the reason if the world can't be exported."""
    _, state, dirs = load_world(world[0])
    try:
        read_chapters(dirs["base"], state)
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=409, detail=describe_error(exc, "")) from exc


@router.get("/cover", response_class=Response)
def get_cover(
    world: tuple[str, Path] = Depends(get_validated_world_slug), cover_chapter: Optional[int] = CoverChapter
) -> Response:
    """The cover the book gets."""
    cfg, state, dirs = load_world(world[0])
    cover = book_cover(dirs["base"], cfg, state, cover_chapter)
    if not cover:
        raise HTTPException(status_code=404, detail="The book has no cover, because there is no font for its title")
    return Response(cover, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{kind}", response_class=Response)
def export_world(
    kind: Literal["epub", "html"],
    world: tuple[str, Path] = Depends(get_validated_world_slug),
    cover_chapter: Optional[int] = CoverChapter,
    characters: bool = Query(True, description="Add the characters at the end"),
) -> Response:
    """Download the world as a book."""
    cfg, state, dirs = load_world(world[0])
    try:
        book = read_book(dirs["base"], cfg, state, cover_chapter, characters)
    except LivingStoryworldError as exc:
        raise HTTPException(status_code=409, detail=describe_error(exc, "")) from exc
    name = file_name(cfg.title, kind)
    return Response(
        export_book(book, kind),
        media_type=FORMATS[kind],
        headers={"Content-Disposition": f"attachment; filename=\"{cfg.slug}.{kind}\"; filename*=UTF-8''{quote(name)}"},
    )
