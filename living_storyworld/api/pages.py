"""A page that was left open must not undo what was changed somewhere else since."""

from __future__ import annotations

from typing import Annotated, Optional, Union

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel

from ..corrections import Entry
from ..models import WorldState
from ..world import StoryChangedError, check_latest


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


class Shown(BaseModel):
    """What the page has in some fields. If one is different by now, nothing changes."""

    name: Optional[str] = None
    description: Optional[str] = None
    looks: Optional[str] = None
    status: Optional[str] = None
    portrait: Optional[str] = None
    other_names: Optional[list[str]] = None  # Has more once another one was joined with it


def refuse_old_page(state: WorldState, latest: Optional[str]) -> None:
    try:
        check_latest(state, latest)
    except StoryChangedError as exc:
        raise HTTPException(status_code=409, detail=exc.explain()) from exc


def refuse_other(now: Union[str, list[str], None], shown: Union[str, list[str], None]) -> None:
    if (now or None) != (shown or None):
        raise HTTPException(status_code=409, detail="This was changed somewhere else in the meantime. Take a look, then try again.")


def refuse_changed(entry: Entry, shown: Shown) -> None:
    for field in shown.model_fields_set:
        refuse_other(getattr(entry, field, None), getattr(shown, field))
