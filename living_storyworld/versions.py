"""The versions of a chapter that was rewritten. The reader can go back to any of them."""

from __future__ import annotations

from dataclasses import replace

from .corrections import keep_corrections
from .models import Chapter, ChapterVersion, WorldState


def _version_of(chapter: Chapter, state: WorldState) -> ChapterVersion:
    return ChapterVersion(replace(chapter, entity_context=None, other_versions=[]), state.entities())


def _in_order(versions: list[ChapterVersion]) -> list[ChapterVersion]:
    return sorted(versions, key=lambda version: version.chapter.version)


def add_version(rewritten: Chapter, before: WorldState) -> None:
    """Keep the chapter that was the latest one before it was rewritten."""
    replaced = before.chapters[-1]
    rewritten.version = len(replaced.other_versions) + 2
    rewritten.other_versions = _in_order([*replaced.other_versions, _version_of(replaced, before)])


def use_version(state: WorldState, number: int) -> Chapter:
    """Make another version the latest chapter, with the people and places as they were after it."""
    current = state.chapters[-1]
    version = next((version for version in current.other_versions if version.chapter.version == number), None)
    if version is None:
        raise LookupError(f"Chapter {current.number} has no version {number}.")
    others = [other for other in current.other_versions if other is not version]
    chapter = replace(
        version.chapter,
        entity_context=current.entity_context,
        other_versions=_in_order([*others, _version_of(current, state)]),
    )
    after = WorldState.from_dict(version.after)
    keep_corrections(after, state, current.number)
    state.characters, state.locations, state.items = after.characters, after.locations, after.items
    state.absent_characters, state.absent_locations = after.absent_characters, after.absent_locations
    state.chapters[-1] = chapter
    return chapter
