from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from ..sample import SAMPLE_PICTURE, add_sample, sample_palette

router = APIRouter(prefix="/api/sample", tags=["sample"])


@router.get("")
def get_sample() -> dict:
    """The picture and the colors of the sample story"""
    return {"picture": "/api/sample/picture", "colors": sample_palette().to_dict()}


@router.get("/picture", response_class=FileResponse)
def get_sample_picture() -> FileResponse:
    # Python 3.11 does not know the type of WebP files.
    return FileResponse(SAMPLE_PICTURE, media_type="image/webp", headers={"Cache-Control": "max-age=86400"})


@router.post("")
def open_sample() -> dict:
    """Add the sample story to the library"""
    return {"slug": add_sample()}
