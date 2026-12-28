"""A page says which services it knows about, so that nothing goes to one that was chosen somewhere else since."""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel

from ..settings import UserSettings


class Painter(BaseModel):
    """What draws. The address is that of your own server."""

    image_provider: str = "none"
    image_address: str = ""


class Services(Painter):
    """What writes and illustrates a chapter."""

    text_provider: str
    text_address: str = ""


def _address(settings: UserSettings, provider: str) -> str:
    return getattr(settings, f"{provider}_base_url", "")


def painter_of(settings: UserSettings) -> Painter:
    image = settings.image_provider
    return Painter(image_provider=image, image_address=_address(settings, image))


def services_of(settings: UserSettings, no_images: bool) -> Services:
    text, painter = settings.text_provider, Painter() if no_images else painter_of(settings)
    return Services(text_provider=text, text_address=_address(settings, text), **painter.model_dump())


def refuse_other_services(now: Painter, known: Optional[Painter], error: str) -> None:
    if known and known != now:
        raise HTTPException(status_code=409, detail={"error": error, "services": now.model_dump()})
