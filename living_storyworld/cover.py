"""Draws a book cover from an illustration and a title."""

import colorsys
import unicodedata
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

TITLE_FONT = Path(__file__).parent / "fonts" / "DMSerifDisplay-Regular.ttf"

WIDTH, HEIGHT = 1600, 2400
PANEL = 840
MARGIN = 120
Color = tuple[int, int, int]
# The green of the app, for books without illustrations.
DEFAULT_COLORS: tuple[Color, Color] = ((45, 77, 65), (244, 239, 228))


def _shade(hue: float, lightness: float, saturation: float) -> Color:
    red, green, blue = (round(value * 255) for value in colorsys.hls_to_rgb(hue, lightness, saturation))
    return red, green, blue


def panel_colors(picture: Image.Image) -> tuple[Color, Color]:
    """A dark and a light shade of the color that stands out in a picture."""
    small = picture.convert("RGB").resize((96, 54)).quantize(10).convert("RGB")
    counted: Any = small.getcolors()
    # Each color as hue, lightness and saturation, with how much of the picture it covers.
    colors = [(count, colorsys.rgb_to_hls(*(value / 255 for value in color))) for count, color in counted]
    hue, _, saturation = max(colors, key=lambda entry: entry[0] ** 0.5 * (entry[1][2] + 0.15))[1]
    return _shade(hue, 0.16, min(saturation, 0.45)), _shade(hue, 0.93, min(saturation, 0.35))


def _without_border(picture: Image.Image) -> Image.Image:
    """Cuts off the paper edge that some art styles come with."""
    edge = Image.new("RGB", picture.size, picture.getpixel((0, 0)))
    box = ImageChops.difference(picture, edge).convert("L").point(lambda value: 255 if value > 40 else 0).getbbox()
    if not box:
        return picture
    width, height = picture.size
    narrow = box[0] + width - box[2] < width * 0.12 and box[1] + height - box[3] < height * 0.12
    return picture.crop(box) if narrow else picture


def _printable(title: str) -> str:
    """The title without what the font can't write, or nothing if that would leave out letters."""
    font = ImageFont.truetype(str(TITLE_FONT), 40)
    missing = bytes(font.getmask("\uffff"))
    printable = ""
    for char in unicodedata.normalize("NFC", title):
        kind = unicodedata.category(char)
        if char.isspace() or (kind[0] != "C" and bytes(font.getmask(char)) != missing):
            printable += char
        elif kind == "Pd":
            printable += "-"
        elif kind[0] not in "CMS":  # invisible characters, marks and symbols such as emoji
            return ""
    return printable.strip()


def _lines(title: str, font: ImageFont.FreeTypeFont, width: float) -> list[str]:
    lines = [""]
    for word in title.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and font.getlength(longer) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def _write_title(cover: Image.Image, title: str, top: int, height: int, color: Color) -> None:
    width = WIDTH - 2 * MARGIN
    for size in range(270, 50, -6):
        font = ImageFont.truetype(str(TITLE_FONT), size)
        lines = _lines(title, font, width)
        step = size * 1.02
        if step * len(lines) <= height - 200 and max(map(font.getlength, lines)) <= width:
            break
    y = top + (height - step * len(lines)) / 2 - step * 0.08
    for number, line in enumerate(lines):
        ImageDraw.Draw(cover).text((MARGIN, y + number * step), line, font=font, fill=color, anchor="la")


def draw_cover(title: str, picture: Optional[Image.Image]) -> bytes:
    """A cover in JPEG format. A title in letters the font doesn't have is left out."""
    dark, light = panel_colors(picture) if picture else DEFAULT_COLORS
    cover = Image.new("RGB", (WIDTH, HEIGHT), dark)
    title = _printable(title)
    top = 0
    if picture:
        top = HEIGHT - PANEL if title else HEIGHT
        art = _without_border(picture.convert("RGB"))
        cover.paste(ImageOps.fit(art, (WIDTH, top), Image.Resampling.LANCZOS), (0, 0))
    if title:
        _write_title(cover, title, top, HEIGHT - top, light)
    return to_jpeg(cover)


def to_jpeg(picture: Image.Image, longest: Optional[int] = None) -> bytes:
    if longest:
        picture = ImageOps.contain(picture, (longest, longest), Image.Resampling.LANCZOS)
    data = BytesIO()
    picture.convert("RGB").save(data, "JPEG", quality=88, optimize=True, progressive=True)
    return data.getvalue()
