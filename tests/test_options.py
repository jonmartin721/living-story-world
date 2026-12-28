"""The story types and art styles that the interface offers are the ones the app has."""

import re
from pathlib import Path

from living_storyworld.config import STYLE_PACKS
from living_storyworld.presets import PRESETS

WORLDS = Path(__file__).parents[1] / "frontend" / "src" / "features" / "worlds"


def offered(name):
    source = (WORLDS / "options.ts").read_text(encoding="utf-8")
    return re.findall(r'"([^"]+)"', source.partition(f"export const {name} = [")[2].partition("]")[0])


def test_every_story_type_can_be_chosen():
    assert sorted(offered("presets")) == sorted(PRESETS)


def test_every_art_style_can_be_chosen_and_has_a_picture():
    assert sorted(offered("styles")) == sorted(STYLE_PACKS)
    assert {picture.stem for picture in (WORLDS / "styles").glob("*.webp")} == set(STYLE_PACKS)
