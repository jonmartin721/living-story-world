"""Draws a book cover from an illustration and a title."""

import colorsys
import re
import unicodedata
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, features

from .memory import UNSPACED

TITLE_FONT = Path(__file__).parent / "fonts" / "DMSerifDisplay-Regular.ttf"
# Fonts that come with Windows, macOS or Linux, for titles in letters the one above lacks.
SYSTEM_FONTS = (
    "times.ttf",
    "YuGothM.ttc",
    "msyh.ttc",
    "malgun.ttf",
    "Times New Roman.ttf",
    "AppleSDGothicNeo.ttc",
    "Arial Unicode.ttf",
    "DejaVuSerif.ttf",
    "NotoSerifCJK-Regular.ttc",
    "NotoSansCJK-Regular.ttc",
)
# Pillow can only draw these scripts, whose letters change with their neighbors, with a library that few systems have.
SHAPED = re.compile("[\u0590-\u109f\u1780-\u17ff]")
# Where a title can go on in the next line, and what can't be taken apart in a long word.
PIECE = re.compile(rf"[{UNSPACED}]\s*|[^\s{UNSPACED}]+\s*")
LETTER = re.compile("\\S[\u0300-\u036f\ufe0f]*\\s*")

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


def _find_font(title: str) -> tuple[str, str]:
    """The first font that has every letter of a title, and the title as it writes it. Nothing if there is none."""
    if SHAPED.search(title) and not features.check("raqm"):
        return "", ""
    for name in (str(TITLE_FONT), *SYSTEM_FONTS):
        try:
            printable = _printable(title, ImageFont.truetype(name, 40))
        except OSError:
            continue
        if printable:
            return name, printable
    return "", ""


def _printable(title: str, font: ImageFont.FreeTypeFont) -> str:
    """The title without what the font can't write, or nothing if that would leave out letters."""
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


def _lines(pieces: list[str], font: ImageFont.FreeTypeFont, width: float) -> list[str]:
    lines = [""]
    for piece in pieces:
        if lines[-1] and font.getlength(f"{lines[-1]}{piece}".rstrip()) > width:
            lines.append("")
        lines[-1] += piece
    return [line.strip() for line in lines]


def _write_title(cover: Image.Image, title: str, font_name: str, top: int, height: int, color: Color) -> None:
    width = WIDTH - 2 * MARGIN
    for size in range(270, 50, -6):
        font = ImageFont.truetype(font_name, size)
        lines = _lines(PIECE.findall(title), font, width)
        step = size * 1.02
        if step * len(lines) <= height - 200 and max(map(font.getlength, lines)) <= width:
            break
    else:
        lines = _lines(LETTER.findall(title), font, width)
    y = top + (height - step * len(lines)) / 2 - step * 0.08
    for number, line in enumerate(lines):
        ImageDraw.Draw(cover).text((MARGIN, y + number * step), line, font=font, fill=color, anchor="la")


def draw_cover(title: str, picture: Optional[Image.Image]) -> Optional[bytes]:
    """A cover in JPEG format, or None without a picture and a title that can be written.

    A title in letters no font has is left out.
    """
    dark, light = panel_colors(picture) if picture else DEFAULT_COLORS
    cover = Image.new("RGB", (WIDTH, HEIGHT), dark)
    font, title = _find_font(title)
    if not picture and not title:
        return None
    top = 0
    if picture:
        top = HEIGHT - PANEL if title else HEIGHT
        art = _without_border(picture.convert("RGB"))
        cover.paste(ImageOps.fit(art, (WIDTH, top), Image.Resampling.LANCZOS), (0, 0))
    if title:
        _write_title(cover, title, font, top, HEIGHT - top, light)
    return to_jpeg(cover)


def to_jpeg(picture: Image.Image, longest: Optional[int] = None) -> bytes:
    if longest and max(picture.size) > longest:
        picture = ImageOps.contain(picture, (longest, longest), Image.Resampling.LANCZOS)
    data = BytesIO()
    picture.convert("RGB").save(data, "JPEG", quality=88, optimize=True, progressive=True)
    return data.getvalue()
