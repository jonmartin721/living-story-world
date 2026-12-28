"""Turns a world into a book: an EPUB, or a web page in a single file."""

from __future__ import annotations

import base64
import re
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Optional

from markdown_it import MarkdownIt
from PIL import Image

from .cover import DEFAULT_COLORS, TITLE_FONT, draw_cover, panel_colors, to_jpeg
from .exceptions import LivingStoryworldError
from .generator import find_chapter_scene_path
from .language import RIGHT_TO_LEFT, language_of
from .memory import without_title
from .models import Chapter, WorldConfig, WorldState

FORMATS = {"epub": "application/epub+zip", "html": "text/html; charset=utf-8"}

# Text in lists below the deepest level is dropped, and a countdown such as "10. 9. 8." has a level for each number.
_markdown = MarkdownIt("commonmark", {"html": False, "xhtmlOut": True, "maxNesting": 100})
# These can't be in an XML file.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


@dataclass
class BookChapter:
    title: str
    text: str
    picture: Optional[bytes]


@dataclass
class Person:
    name: str
    description: str
    portrait: Optional[bytes]


@dataclass
class Book:
    id: str
    title: str
    premise: str
    language: str
    # None when there is nothing to put on it. E-readers show the title then.
    cover: Optional[bytes]
    # The picture on the cover and its colors, for the top of the web page.
    picture: Optional[bytes]
    colors: tuple[tuple[int, int, int], tuple[int, int, int]]
    chapters: list[BookChapter]
    people: list[Person]


def _text(value: str) -> str:
    return escape(_CONTROL.sub("", value))


def _html(markdown: str, title: str) -> str:
    tokens = _markdown.parse(without_title(markdown, title))
    for token in tokens:
        if token.type in ("heading_open", "heading_close"):
            # The chapter title is the only heading above these.
            token.tag = "h3"
        # Links and pictures in the text would point outside the book.
        token.children = [
            child for child in token.children or () if child.type not in ("link_open", "link_close", "image")
        ]
    return _CONTROL.sub("", _markdown.renderer.render(tokens, _markdown.options, {}))


def _open(path: Path) -> Optional[Image.Image]:
    try:
        return Image.open(path).convert("RGB")
    # What Pillow does with a damaged file depends on where the damage is.
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def _scene(base_dir: Path, chapter: Chapter) -> Optional[Image.Image]:
    address = find_chapter_scene_path(base_dir, base_dir.name, chapter)
    return _open(base_dir / address.removeprefix(f"/worlds/{base_dir.name}/")) if address else None


def _cover_picture(base_dir: Path, state: WorldState, chapter_num: Optional[int]) -> Optional[Image.Image]:
    """The illustration of one chapter, or the latest one there is."""
    for chapter in reversed(state.chapters):
        if chapter_num in (None, chapter.number) and (picture := _scene(base_dir, chapter)):
            return picture
    return None


def read_chapters(base_dir: Path, state: WorldState) -> list[str]:
    """The Markdown of every chapter, or an error if there can't be a book."""
    if not state.chapters:
        raise LivingStoryworldError("This world has no chapters yet")
    texts = []
    for chapter in state.chapters:
        try:
            texts.append((base_dir / "chapters" / chapter.filename).read_text("utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            raise LivingStoryworldError(f"The file of chapter {chapter.number} could not be read") from exc
    return texts


def book_cover(
    base_dir: Path, cfg: WorldConfig, state: WorldState, cover_chapter: Optional[int] = None
) -> Optional[bytes]:
    return draw_cover(cfg.title, _cover_picture(base_dir, state, cover_chapter))


def read_book(
    base_dir: Path, cfg: WorldConfig, state: WorldState, cover_chapter: Optional[int] = None, characters: bool = True
) -> Book:
    chapters, texts = [], read_chapters(base_dir, state)
    for chapter, text in zip(state.chapters, texts):
        scene, title = _scene(base_dir, chapter), chapter.title.strip() or f"Chapter {chapter.number}"
        chapters.append(BookChapter(title, _html(text, title), to_jpeg(scene) if scene else None))
    people = []
    for person in state.characters.values() if characters else ():
        portrait = _open(base_dir / "media" / "portraits" / person.portrait) if person.portrait else None
        people.append(Person(person.name, person.description or "", to_jpeg(portrait, 640) if portrait else None))
    people.sort(key=lambda person: not person.portrait)
    picture = _cover_picture(base_dir, state, cover_chapter)
    first = state.chapters[0]
    begun = min(
        (version.generated_at for version in (first, *(other.chapter for other in first.other_versions))),
        key=lambda time: time or "",
    )
    return Book(
        # Stays the same, so that a newer copy replaces the older one in a library.
        id=f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'{cfg.slug}/{begun}')}",
        title=cfg.title,
        premise=cfg.theme,
        language=language_of("\n".join(texts)),
        cover=draw_cover(cfg.title, picture),
        picture=to_jpeg(picture) if picture else None,
        colors=panel_colors(picture) if picture else DEFAULT_COLORS,
        chapters=chapters,
        people=people,
    )


EPUB_STYLE = """
body { margin: 0 5%; line-height: 1.5; overflow-wrap: break-word; }
h1, h2, h3 { font-weight: normal; line-height: 1.2; text-align: start; hyphens: none; }
h1 { font-size: 2.2em; margin: 25% 0 0.6em; }
h2 { font-size: 1.7em; margin: 2em 0 1em; }
h3 { font-size: 1.2em; margin: 1.5em 0 0.5em; }
p { margin: 0; text-indent: 1.3em; }
.premise p, .person p, figure + p, h2 + p, h3 + p, hr + p, pre + p { text-indent: 0; }
hr { width: 20%; margin: 1.5em auto; border: 0; border-top: 1px solid; }
blockquote { margin: 1em 1.3em; }
pre { white-space: pre-wrap; }
figure { margin: 0 0 1.5em; text-align: center; }
img { max-width: 100%; }
nav ol { padding-inline-start: 1.5em; }
nav li { margin: 0.5em 0; }
.cover { margin: 0; text-align: center; }
.cover img { max-height: 100vh; }
.person { margin: 0 0 2em; page-break-inside: avoid; break-inside: avoid; }
.person img { width: 45%; }
.person h3 { margin-top: 0.5em; }
""".lstrip()

_PAGE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" {language}>
<head><title>{title}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body{attributes}>
{body}
</body>
</html>
"""


def make_epub(book: Book) -> bytes:
    language = f'lang="{book.language}" xml:lang="{book.language}"'
    direction = "rtl" if book.language in RIGHT_TO_LEFT else "ltr"

    def make_page(title: str, body: str, attributes: str = "") -> str:
        return _PAGE.format(
            title=_text(title), body=body, attributes=attributes, language=f'{language} dir="{direction}"'
        )

    pages: list[tuple[str, str, str]] = []
    pictures = {}
    if book.cover:
        pictures["cover.jpg"] = book.cover
        body = '<img src="cover.jpg" alt="Cover"/>'
        pages.append(("cover", "Cover", make_page("Cover", body, ' class="cover" epub:type="cover"')))
    title = f"<h1>{_text(book.title)}</h1>\n<div class=\"premise\"><p>{_text(book.premise)}</p></div>"
    pages.append(("title", "Title page", make_page(book.title, title, ' epub:type="titlepage"')))
    for number, chapter in enumerate(book.chapters, 1):
        name, figure = f"chapter-{number:04d}", ""
        if chapter.picture:
            pictures[f"{name}.jpg"] = chapter.picture
            alt = f"Illustration for {_text(chapter.title)}"
            figure = f'<figure><img src="{name}.jpg" alt="{alt}"/></figure>\n'
        body = f"<h2>{_text(chapter.title)}</h2>\n{figure}{chapter.text}"
        pages.append((name, chapter.title, make_page(chapter.title, body, ' epub:type="chapter"')))
    if book.people:
        body = "<h2>Characters</h2>\n"
        for number, person in enumerate(book.people, 1):
            portrait = ""
            if person.portrait:
                pictures[f"person-{number}.jpg"] = person.portrait
                portrait = f'<img src="person-{number}.jpg" alt="{_text(person.name)}"/>'
            body += f'<div class="person">{portrait}<h3>{_text(person.name)}</h3><p>{_text(person.description)}</p></div>\n'
        pages.append(("characters", "Characters", make_page("Characters", body)))

    before = len(pages) - len(book.chapters) - bool(book.people)
    links = "\n".join(f'<li><a href="{name}.xhtml">{_text(label)}</a></li>' for name, label, _ in pages[before:])
    cover_link = '<li><a epub:type="cover" href="cover.xhtml">Cover</a></li>\n' if book.cover else ""
    contents = f"""<nav epub:type="toc" id="toc"><h2>Contents</h2><ol>
{links}
</ol></nav>
<nav epub:type="landmarks" hidden=""><ol>
{cover_link}<li><a epub:type="toc" href="contents.xhtml#toc">Contents</a></li>
<li><a epub:type="bodymatter" href="chapter-0001.xhtml">Start of the story</a></li>
</ol></nav>"""
    pages.insert(before, ("contents", "Contents", make_page("Contents", contents)))

    items = [
        f'<item id="{name}" href="{name}.xhtml" media-type="application/xhtml+xml"'
        + (' properties="nav"/>' if name == "contents" else "/>")
        for name, _, _ in pages
    ] + [
        f'<item id="{name.replace(".", "-")}" href="{name}" media-type="image/jpeg"'
        + (' properties="cover-image"/>' if name == "cover.jpg" else "/>")
        for name in pictures
    ]
    lines = "\n".join(items)
    order = "\n".join(f'<itemref idref="{name}"/>' for name, _, _ in pages)
    package = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="{book.language}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="book-id">{book.id}</dc:identifier>
<dc:title>{_text(book.title)}</dc:title>
<dc:language>{book.language}</dc:language>
<dc:description>{_text(book.premise) or "A story"}</dc:description>
<meta property="dcterms:modified">{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}</meta>
<meta property="schema:accessMode">textual</meta>
<meta property="schema:accessMode">visual</meta>
<meta property="schema:accessModeSufficient">textual</meta>
<meta property="schema:accessibilityFeature">alternativeText</meta>
<meta property="schema:accessibilityFeature">tableOfContents</meta>
<meta property="schema:accessibilityFeature">readingOrder</meta>
<meta property="schema:accessibilityHazard">none</meta>
<meta name="generator" content="Living Storyworld"/>
{'<meta name="cover" content="cover-jpg"/>' if book.cover else ""}
</metadata>
<manifest>
<item id="style" href="style.css" media-type="text/css"/>
{lines}
</manifest>
<spine page-progression-direction="{direction}">
{order}
</spine>
</package>
"""
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="book/package.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
    data = BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as epub:
        # Readers look for this one first, and uncompressed.
        epub.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        epub.writestr("META-INF/container.xml", container)
        epub.writestr("book/package.opf", package)
        epub.writestr("book/style.css", EPUB_STYLE)
        for name, _, page in pages:
            epub.writestr(f"book/{name}.xhtml", page)
        for name, picture in pictures.items():
            epub.writestr(f"book/{name}", picture, zipfile.ZIP_STORED)
    return data.getvalue()


HTML_STYLE = """
@font-face { font-family: Title; src: url(data:font/ttf;base64,FONT) format("truetype"); font-display: swap; }
:root { color-scheme: light dark; --paper: #f8f5ee; --ink: #26231f; --muted: #6b655b; --line: #ddd6c8; }
@media (prefers-color-scheme: dark) { :root { --paper: #1f211f; --ink: #e8e4d9; --muted: #a5a294; --line: #3c403c; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 1.2rem/1.75 Georgia, "Times New Roman", serif;
  overflow-wrap: anywhere; }
img { display: block; max-width: 100%; }
h1, h2, h3 { margin: 0; font-weight: normal; line-height: 1.1; text-wrap: balance; }
h1, h2 { font-family: Title, Georgia, serif; }
a { color: inherit; text-decoration-thickness: 1px; text-underline-offset: 0.2em; }
header { background: DARK; color: LIGHT; }
header img { width: 100%; height: min(56vh, 57vw); object-fit: cover; object-position: 50% 26%; }
header div { max-width: 60rem; margin: auto; padding: clamp(2rem, 6vw, 4.5rem) 1.5rem; }
h1 { font-size: clamp(2.8rem, 9vw, 6rem); }
header p { max-width: 36rem; margin: 1.5rem 0 0; }
nav, .text { max-width: 40rem; margin-inline: auto; padding-inline: 1.5rem; }
.people > h2 { max-width: 60rem; margin-inline: auto; padding-inline: 1.5rem; }
nav { margin-block: 4rem; }
nav ol { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--line); }
nav a { display: block; padding: 0.6rem 0; border-bottom: 1px solid var(--line); text-decoration: none; }
nav a:hover { text-decoration: underline; }
article { padding-block: 3rem; }
h2 { margin-bottom: 2rem; font-size: clamp(2.2rem, 6vw, 3.2rem); }
figure { max-width: 60rem; margin: 2rem auto; }
.text h3 { margin: 2.5rem 0 1rem; font-size: 1.4rem; }
.text p, .text pre { margin: 0 0 1.3em; }
.text pre { white-space: pre-wrap; font-size: 1rem; }
.text hr { width: 6rem; margin: 2.5rem auto; border: 0; border-top: 1px solid var(--muted); }
blockquote { margin: 0 0 1.3em; padding-inline-start: 1.3rem; border-inline-start: 1px solid var(--muted); }
.people { padding-bottom: 5rem; }
.people ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr)); gap: 2.5rem 2rem;
  max-width: 60rem; margin: 2rem auto 0; padding: 0 1.5rem; list-style: none; font-size: 1rem; line-height: 1.6; }
.people h3 { margin: 1rem 0 0.4rem; font-size: 1.3rem; }
.people p { margin: 0; color: var(--muted); }
@page { margin: 18mm 16mm; }
@page :first { margin: 0; }
@media print {
  :root { --paper: #fff; --ink: #000; --muted: #444; --line: #ccc; }
  body { font-size: 11pt; line-height: 1.5; }
  header { min-height: 100vh; print-color-adjust: exact; }
  header div { padding-inline: 16mm; }
  nav, .text, .people > h2, .people ul { padding-inline: 0; }
  nav { margin-block: 0; }
  article, .people, nav { break-before: page; padding-block: 0; }
  h2, h3 { break-after: avoid; }
  figure img { max-height: 45vh; margin: auto; }
  .people li { break-inside: avoid; }
}
""".strip()


def _embed(picture: bytes) -> str:
    return f"data:image/jpeg;base64,{base64.b64encode(picture).decode()}"


def make_html(book: Book) -> bytes:
    style = HTML_STYLE
    for name, color in zip(("DARK", "LIGHT"), book.colors):
        style = style.replace(name, "#{:02x}{:02x}{:02x}".format(*color))
    style = style.replace("FONT", base64.b64encode(TITLE_FONT.read_bytes()).decode())
    art = f'<img src="{_embed(book.picture)}" alt="">' if book.picture else ""
    links, chapters = "", ""
    for number, chapter in enumerate(book.chapters, 1):
        title = _text(chapter.title)
        links += f'<li><a href="#chapter-{number}">{title}</a></li>\n'
        figure = ""
        if chapter.picture:
            figure = f'<figure><img src="{_embed(chapter.picture)}" alt="Illustration for {title}"></figure>\n'
        chapters += f"""<article id="chapter-{number}">
<div class="text"><h2>{title}</h2></div>
{figure}<div class="text">
{chapter.text}</div>
</article>
"""
    people = ""
    if book.people:
        links += '<li><a href="#characters">Characters</a></li>\n'
        for person in book.people:
            portrait = f'<img src="{_embed(person.portrait)}" alt="">' if person.portrait else ""
            people += f"<li>{portrait}<h3>{_text(person.name)}</h3><p>{_text(person.description)}</p></li>\n"
        people = f'<section class="people" id="characters">\n<h2>Characters</h2>\n<ul>\n{people}</ul>\n</section>\n'
    page = f"""<!DOCTYPE html>
<html lang="{book.language}" dir="{'rtl' if book.language in RIGHT_TO_LEFT else 'ltr'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{_text(book.premise)}">
<meta name="generator" content="Living Storyworld">
<title>{_text(book.title)}</title>
<style>
{style}
</style>
</head>
<body>
<header>{art}<div><h1>{_text(book.title)}</h1><p>{_text(book.premise)}</p></div></header>
<nav aria-label="Contents"><ol>
{links}</ol></nav>
<main>
{chapters}{people}</main>
</body>
</html>
"""
    return page.encode()


def export_book(book: Book, kind: str) -> bytes:
    return make_epub(book) if kind == "epub" else make_html(book)


def file_name(title: str, kind: str) -> str:
    """The title as a file name that every system accepts."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", title)
    # Systems count the length in bytes.
    name = name.encode(errors="ignore")[:200].decode(errors="ignore").strip(" .")
    if re.fullmatch(r"(?i)con|prn|aux|nul|(com|lpt)\d", name):
        name += "_"
    return f"{name or 'story'}.{kind}"
