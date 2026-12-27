"""The colors a world takes from its pictures."""

import colorsys

import pytest
from PIL import Image

from living_storyworld.palette import MOODS, mood_palette, picture_palette
from living_storyworld.presets import PRESETS


def picture(main, small=None):
    image = Image.new("RGB", (160, 90), main)
    if small:
        image.paste(small, (100, 20, 130, 60))
    return image


def rgb(color):
    return [value / 255 for value in bytes.fromhex(color[1:])]


def hue(color):
    return colorsys.rgb_to_hsv(*rgb(color))[0] * 360


def contrast_of(*colors):
    def luminance(color):
        red, green, blue = (value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in rgb(color))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue + 0.05

    darker, lighter = sorted(map(luminance, colors))
    return lighter / darker


def check_readable(palette):
    for ground, raised, _, ink, soft, glow, on_glow, field in (palette["dark"], palette["light"]):
        assert min(contrast_of(ink, ground), contrast_of(ink, raised)) >= 10
        assert min(contrast_of(soft, ground), contrast_of(soft, raised)) >= 4.5
        assert min(contrast_of(glow, ground), contrast_of(glow, raised), contrast_of(on_glow, glow)) >= 4.5
        assert min(contrast_of(field, ground), contrast_of(field, raised)) >= 3


@pytest.mark.parametrize("main", ["#101820", "#f4f0e0", "#ff0000", "#00ff00", "#0000ff", "#ffff00", "#808080", "#000000", "#ffffff", "#5e00ff"])
@pytest.mark.parametrize("small", [None, "#ffd000", "#ff40a0", "#00e0ff"])
def test_text_is_readable_whatever_is_in_the_picture(main, small):
    check_readable(picture_palette([picture(main, small)]).to_dict())


def test_the_ground_follows_the_main_color_and_the_button_the_vivid_one():
    ground, *_, glow, _, _ = picture_palette([picture("#28486a", "#f0c020")]).to_dict()["dark"]
    assert 190 < hue(ground) < 230
    assert 35 < hue(glow) < 60


def test_a_vivid_coat_does_not_outweigh_a_muted_sky():
    scene = picture("#5a7088")
    scene.paste("#e0b020", (80, 0, 140, 90))
    ground, *_, glow, _, _ = picture_palette([scene]).to_dict()["dark"]
    assert 190 < hue(ground) < 230
    assert 35 < hue(glow) < 60


def test_every_picture_of_the_world_counts():
    blue, coat = picture("#28486a"), picture("#28486a", "#f0c020")
    assert 190 < hue(picture_palette([blue]).to_dict()["dark"][5]) < 260
    assert 35 < hue(picture_palette([blue, coat]).to_dict()["dark"][5]) < 60


def test_a_picture_in_black_and_white_gets_no_colors():
    ground, *_, ink, _, glow, on_glow, _ = picture_palette([picture("#404040", "#e0e0e0")]).to_dict()["dark"]
    assert (glow, on_glow) == (ink, ground)


def test_a_little_color_does_not_tint_the_ground():
    scene = picture("#202020")
    scene.paste("#6a5020", (0, 0, 20, 30))
    ground, *_, glow, _, _ = picture_palette([scene]).to_dict()["dark"]
    assert max(rgb(ground)) - min(rgb(ground)) < 0.04
    assert 25 < hue(glow) < 60


@pytest.mark.parametrize("main, prefers", [("#28486a", "dark"), ("#f0e4c8", "light")])
def test_bright_pictures_prefer_a_light_ground(main, prefers):
    assert picture_palette([picture(main)]).prefers == prefers


def test_every_mood_has_colors_of_its_own():
    assert set(MOODS) == set(PRESETS)
    for mood in MOODS:
        check_readable(mood_palette(mood).to_dict())
    assert mood_palette("made-up") == mood_palette("cozy-adventure")
