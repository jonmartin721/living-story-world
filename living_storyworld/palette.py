"""Picks the colors of the interface from an illustration, once on a dark and once on a light ground."""

import math
from dataclasses import astuple, dataclass
from typing import Sequence

from PIL import Image

# A picture this bright on average looks better on a light ground.
LIGHT_PICTURE = 0.6
# From this chroma on, a color no longer looks gray.
COLORFUL = 0.03
YELLOW = (math.radians(50), math.radians(115))
HUES = 24
# For each story type: the hue and chroma of the ground, those of the accent, and the brightness.
MOODS = {
    "cozy-adventure": (160, 0.03, 80, 0.13, 0.4),
    "noir-mystery": (260, 0.01, 85, 0.08, 0.2),
    "epic-fantasy": (285, 0.034, 85, 0.13, 0.4),
    "solarpunk-explorer": (150, 0.02, 150, 0.14, 0.8),
    "gothic-horror": (15, 0.03, 22, 0.15, 0.2),
    "space-opera": (268, 0.034, 205, 0.12, 0.2),
    "slice-of-life": (70, 0.018, 35, 0.14, 0.8),
    "cosmic-horror": (195, 0.034, 145, 0.15, 0.2),
    "cyberpunk-noir": (310, 0.034, 195, 0.13, 0.2),
    "whimsical-fairy-tale": (340, 0.02, 355, 0.14, 0.8),
    "post-apocalyptic": (65, 0.022, 48, 0.14, 0.4),
    "historical-intrigue": (80, 0.022, 30, 0.13, 0.8),
}
Lab = tuple[float, float, float]  # OKLab: lightness 0 to 1, green to red, blue to yellow
Lch = tuple[float, float, float]  # The same as lightness, chroma and hue in radians


@dataclass(frozen=True)
class Colors:
    ground: str
    raised: str  # Panels and fields
    edge: str  # Lines around them
    ink: str
    soft: str  # Less important text
    glow: str  # What to click next
    on_glow: str
    field: str  # Lines around what can be typed in or chosen


@dataclass(frozen=True)
class Palette:
    dark: Colors
    light: Colors
    prefers: str  # Whichever suits the picture: dark or light

    def to_dict(self) -> dict:
        return {"dark": list(astuple(self.dark)), "light": list(astuple(self.light)), "prefers": self.prefers}


def _linear(value: float) -> float:
    """A share of the light of a screen from the value it is given, 0 to 1 each."""
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _lab(red: float, green: float, blue: float) -> Lab:
    """OKLab from RGB, 0 to 255 each."""
    r, g, b = (_linear(value / 255) for value in (red, green, blue))
    long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    medium = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * long + 0.7936177850 * medium - 0.0040720468 * short,
        1.9779984951 * long - 2.4285922050 * medium + 0.4505937099 * short,
        0.0259040371 * long + 0.7827717662 * medium - 0.8086757660 * short,
    )


def _rgb(lightness: float, chroma: float, hue: float) -> tuple[float, float, float]:
    """Linear RGB, 0 to 1 each, with less chroma if a screen can't show that much."""
    while True:
        a, b = chroma * math.cos(hue), chroma * math.sin(hue)
        long = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
        medium = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
        short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
        color = (
            4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
            -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
            -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short,
        )
        if chroma < 0.004 or all(-0.0005 <= value <= 1.0005 for value in color):
            red, green, blue = (min(1.0, max(0.0, value)) for value in color)
            return red, green, blue
        chroma *= 0.95


def _screen(color: Lch) -> bytes:
    """The color as a screen gets it: RGB, 0 to 255 each."""
    values = (value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055 for value in _rgb(*color))
    return bytes(round(value * 255) for value in values)


def _hex(color: Lch) -> str:
    return f"#{_screen(color).hex()}"


def _light(color: Lch) -> float:
    red, green, blue = (_linear(value / 255) for value in _screen(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue + 0.05


def _contrast(one: Lch, other: Lch) -> float:
    """The contrast ratio that the WCAG guidelines define."""
    darker, lighter = sorted(map(_light, (one, other)))
    return lighter / darker


def _readable(color: Lch, behind: Lch, ratio: float) -> Lch:
    """The color, moved away from what is behind it until the contrast is high enough."""
    lightness, chroma, hue = color
    step = 0.01 if lightness > behind[0] else -0.01
    while _contrast((lightness, chroma, hue), behind) < ratio and 0 < lightness < 1:
        lightness += step
    return lightness, chroma, hue


def _between(low: float, value: float, high: float) -> float:
    return max(low, min(value, high))


def _colors(base: Lch, accent: Lch, dark: bool) -> Colors:
    _, chroma, hue = base
    tint = min(chroma, 0.034 if dark else 0.022)
    # Lightness of the ground, panels, lines, text and less important text
    steps = (0.24, 0.31, 0.44, 0.945, 0.79) if dark else (0.93, 0.885, 0.76, 0.24, 0.43)
    ground: Lch = (steps[0], tint, hue)
    raised: Lch = (steps[1], tint * 1.15, hue)
    edge: Lch = (steps[2], tint * 1.3, hue)
    ink = _readable((steps[3], tint * 0.3, hue), raised, 11)
    soft = _readable((steps[4], tint * 0.8, hue), raised, 5)
    field = _readable(edge, raised, 3)
    if accent[1] < COLORFUL:
        # A picture in black and white
        return Colors(*(_hex(color) for color in (ground, raised, edge, ink, soft, ink, ground, field)))
    lightness, vivid, hue = accent
    if not dark and YELLOW[0] < hue < YELLOW[1]:
        hue = YELLOW[0]  # Dark yellow looks like olive, dark orange still looks warm.
    glow = _readable((_between(0.8, lightness, 0.86) if dark else 0.5, vivid, hue), raised, 4.5)
    on_glow = _readable((0.2, 0.03, hue) if dark else (0.98, 0.01, hue), glow, 5)
    return Colors(*(_hex(color) for color in (ground, raised, edge, ink, soft, glow, on_glow, field)))


def make_palette(base: Lch, accent: Lch, brightness: float) -> Palette:
    return Palette(_colors(base, accent, True), _colors(base, accent, False), "light" if brightness >= LIGHT_PICTURE else "dark")


def mood_palette(preset: str) -> Palette:
    """Colors for a world without pictures."""
    hue, chroma, accent, vivid, brightness = MOODS.get(preset, MOODS["cozy-adventure"])
    return make_palette((0.5, chroma, math.radians(hue)), (0.83, vivid, math.radians(accent)), brightness)


def _average(pixels: list[Lab]) -> Lch:
    lightness, a, b = (sum(values) / len(pixels) for values in zip(*pixels))
    return lightness, math.hypot(a, b), math.atan2(b, a) % math.tau


def _apart(one: float, other: float) -> float:
    """How far apart two hues are, from 0 to 1."""
    turn = abs(one - other) % math.tau
    return min(turn, math.tau - turn) / math.pi


def picture_palette(pictures: Sequence[Image.Image]) -> Palette:
    """One palette for all illustrations of a world."""
    size = (64, 36) if len(pictures) < 5 else (32, 18)
    pixels: list[Lab] = []
    for picture in pictures:
        values = iter(picture.convert("RGB").resize(size, Image.Resampling.NEAREST).tobytes())
        pixels += [_lab(*color) for color in zip(values, values, values)]
    brightness = sum(pixel[0] for pixel in pixels) / len(pixels)

    slices: list[list[Lab]] = [[] for _ in range(HUES)]
    for pixel in pixels:
        if math.hypot(pixel[1], pixel[2]) > COLORFUL:
            slices[int(math.atan2(pixel[2], pixel[1]) % math.tau / math.tau * HUES) % HUES].append(pixel)
    colored = sum(map(len, slices)) / len(pixels)
    if colored < 0.02:
        gray = _average(pixels)
        return make_palette(gray, gray, brightness)

    def around(number: int) -> list[Lab]:
        return slices[number - 1] + slices[number] + slices[(number + 1) % HUES]

    def color(pixel: Lab) -> float:
        return math.hypot(pixel[1], pixel[2])

    # The ground continues the color that covers the most, and stays gray where little of the picture has any.
    # What to click gets the most vivid color, rather a different one.
    lightness, chroma, hue = _average(max(map(around, range(HUES)), key=len))
    base = lightness, chroma * min(1.0, colored * 4), hue
    accent, strength = base, 0.0
    for group in map(around, range(HUES)):
        vivid = sorted(group, key=color)[-max(1, len(group) // 5) :] if len(group) > len(pixels) / 200 else []
        if vivid:
            candidate = _average(vivid)
            score = candidate[1] * len(group) ** 0.15 * (0.7 + 0.6 * _apart(candidate[2], base[2]))
            if score > strength:
                accent, strength = candidate, score
    return make_palette(base, (accent[0], _between(0.09, accent[1] * 1.15, 0.17), accent[2]), brightness)
