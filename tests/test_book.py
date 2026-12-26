"""Exporting a world as an EPUB or a web page."""

import base64
import re
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from living_storyworld.book import file_name
from living_storyworld.cover import DEFAULT_COLORS, HEIGHT, PANEL, TITLE_FONT, WIDTH, draw_cover
from living_storyworld.models import Chapter, Character
from living_storyworld.webapp import app
from living_storyworld.world import save_world

RED, BLUE = (170, 40, 30), (30, 60, 160)


@pytest.fixture(autouse=True)
def world_folder(stored_world, monkeypatch):
    monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", stored_world[2].parent)


@pytest.fixture
def illustrated_world(stored_world):
    """Two chapters with a picture, one without, and two characters."""
    cfg, state, base = stored_world
    cfg.title = 'Salt & "Iron" <1>'
    texts = [
        '<!-- {"scene": "a & b"} -->\n# Low Tide\n\nShe said _no_ & left.\n\n***\n\n## Later\n\nA <b>bell</b> rang.',
        "# The Bell\n\nIt rang\x0b twice. See [the map](../../secret.html).![x](../../secret.png)",
        "# Fog\n\nNothing moved.",
    ]
    for folder in ("chapters", "media/scenes", "media/portraits"):
        (base / folder).mkdir(parents=True, exist_ok=True)
    for number, text in enumerate(texts, 1):
        (base / f"chapters/chapter-{number}.md").write_text(text, encoding="utf-8")
        state.chapters.append(
            Chapter(number, text.split("# ")[1].split("\n")[0], f"chapter-{number}.md", scene_filename="")
        )
    for chapter, color in zip(state.chapters, (RED, BLUE)):
        chapter.scene_filename = f"scene-{chapter.number}.png"
        Image.new("RGB", (320, 180), color).save(base / "media/scenes" / chapter.scene_filename)
    Image.new("RGB", (80, 100), RED).save(base / "media/portraits/mara.png")
    state.characters = {
        "tom": Character("tom", "Tom", description="Rings the bell."),
        "mara": Character("mara", "Mara <3", description="A diver & a liar.", portrait="mara.png"),
    }
    save_world(cfg.slug, cfg, state)
    return cfg, state, base


def _download(kind, **options):
    response = TestClient(app).get(f"/api/worlds/harbor/export/{kind}", params=options)
    assert response.status_code == 200, response.text
    return response


def _open_epub(**options):
    epub = zipfile.ZipFile(BytesIO(_download("epub", **options).content))
    pages = {name: epub.read(name).decode() for name in epub.namelist() if name.endswith((".xhtml", ".opf", ".xml"))}
    return epub, pages


def _top_color(picture: bytes):
    return Image.open(BytesIO(picture)).convert("RGB").getpixel((WIDTH // 2, 200))


def _close(color, expected):
    return all(abs(one - other) < 12 for one, other in zip(color, expected))


def test_an_epub_holds_the_whole_story(illustrated_world):
    epub, pages = _open_epub()
    first = epub.infolist()[0]
    assert (first.filename, first.compress_type) == ("mimetype", zipfile.ZIP_STORED)
    assert epub.read("mimetype") == b"application/epub+zip"
    for page in pages.values():
        ET.fromstring(page)

    package = ET.fromstring(pages["book/package.opf"])
    opf = "{http://www.idpf.org/2007/opf}"
    items = {item.get("id"): item.get("href") for item in package.iter(f"{opf}item")}
    assert {f"book/{href}" for href in items.values()} | {
        "mimetype",
        "META-INF/container.xml",
        "book/package.opf",
    } == set(epub.namelist())
    assert [items[entry.get("idref")] for entry in package.iter(f"{opf}itemref")] == [
        "cover.xhtml",
        "title.xhtml",
        "contents.xhtml",
        "chapter-0001.xhtml",
        "chapter-0002.xhtml",
        "chapter-0003.xhtml",
        "characters.xhtml",
    ]
    assert package.find(".//{http://purl.org/dc/elements/1.1/}title").text == 'Salt & "Iron" <1>'
    marked = {item.get("properties"): item.get("href") for item in package.iter(f"{opf}item") if item.get("properties")}
    assert marked == {"nav": "contents.xhtml", "cover-image": "cover.jpg"}
    contents = ET.fromstring(pages["book/contents.xhtml"]).iter("{http://www.w3.org/1999/xhtml}a")
    listed = {link.text: link.get("href") for link in contents}
    assert listed["Low Tide"] == "chapter-0001.xhtml" and listed["Characters"] == "characters.xhtml"
    assert {link.split("#")[0] for link in listed.values()} <= set(items.values())

    chapter = pages["book/chapter-0001.xhtml"]
    assert "<h2>Low Tide</h2>" in chapter and chapter.count("Low Tide</") == 2  # the page title and the heading
    assert "scene" not in chapter and "<em>no</em> &amp; left" in chapter
    assert "<h3>Later</h3>" in chapter and "&lt;b&gt;bell&lt;/b&gt;" in chapter
    assert "<p>It rang twice. See the map.</p>" in pages["book/chapter-0002.xhtml"]
    assert "<img" not in pages["book/chapter-0003.xhtml"]
    people = pages["book/characters.xhtml"]
    assert people.index("Mara &lt;3") < people.index("Tom") and "A diver &amp; a liar." in people


def test_the_same_world_keeps_its_book_id(illustrated_world):
    ids = {re.search("urn:uuid:[^<]+", _open_epub()[1]["book/package.opf"])[0] for _ in range(2)}
    assert len(ids) == 1


def test_the_web_page_needs_no_other_files(illustrated_world):
    response = _download("html")
    page = response.content.decode()

    class Links(HTMLParser):
        found: list[str] = []
        ids: list[str] = []

        def handle_starttag(self, tag, attributes):
            assert tag not in ("script", "b", "link")
            self.found += [value for name, value in attributes if name in ("src", "href")]
            self.ids += [f"#{value}" for name, value in attributes if name == "id"]

    links = Links()
    links.feed(page)
    pictures = [link for link in links.found if link.startswith("data:image/jpeg;base64,")]
    assert len(pictures) == 1 + 2 + 1  # at the top, two illustrations and a portrait
    assert [link for link in links.found if link not in pictures] == links.ids
    assert len(links.ids) == 4 and "She said <em>no</em> &amp; left." in page and "Nothing moved." in page
    assert "url(data:font/ttf;base64," in page and "Salt &amp; &quot;Iron&quot; &lt;1&gt;" in page


@pytest.mark.parametrize("kind", ["epub", "html"])
def test_characters_can_be_left_out(illustrated_world, kind):
    if kind == "epub":
        epub, _ = _open_epub(characters=False)
        assert not [name for name in epub.namelist() if "character" in name or "person" in name]
    else:
        assert "Mara" not in _download(kind, characters=False).text


def test_the_cover_uses_the_latest_picture_or_the_chosen_one(illustrated_world):
    client = TestClient(app)
    for options, color in (({}, BLUE), ({"cover_chapter": 1}, RED)):
        cover = client.get("/api/worlds/harbor/export/cover", params=options)
        assert cover.headers["content-type"] == "image/jpeg"
        assert _close(_top_color(cover.content), color)
        epub, _ = _open_epub(**options)
        assert epub.read("book/cover.jpg") == cover.content
        page = _download("html", **options).text
        top = Image.open(BytesIO(base64.b64decode(re.search("<header><img src=\"data:image/jpeg;base64,([^\"]+)", page)[1])))
        assert _close(top.getpixel((9, 9)), color)


def test_the_download_has_a_readable_name(illustrated_world):
    header = _download("epub").headers["content-disposition"]
    assert header == "attachment; filename=\"harbor.epub\"; filename*=UTF-8''Salt%20%26%20Iron%201.epub"


@pytest.mark.parametrize(
    "title,expected",
    [
        ("A/B: C?", "AB C.epub"),
        ("Été 2", "Été 2.epub"),
        ("...", "story.epub"),
        ("Con", "Con_.epub"),
        ("潮" * 200, "潮" * 66 + ".epub"),
    ],
)
def test_file_names_work_on_every_system(title, expected):
    assert file_name(title, "epub") == expected


def test_a_world_without_pictures_gets_a_plain_cover(illustrated_world):
    cfg, state, _ = illustrated_world
    for chapter in state.chapters:
        chapter.scene_filename = ""
    save_world(cfg.slug, cfg, state)
    epub, _ = _open_epub(characters=False)
    assert [name for name in epub.namelist() if name.endswith(".jpg")] == ["book/cover.jpg"]
    assert _close(_top_color(epub.read("book/cover.jpg")), DEFAULT_COLORS[0])
    assert 'src="data:image' not in _download("html", characters=False).text


def test_unfinished_or_damaged_worlds_say_what_is_wrong(stored_world):
    cfg, state, base = stored_world
    client = TestClient(app)

    def problems():
        answers = [client.get(f"/api/worlds/harbor/export{path}") for path in ("", "/epub", "/html")]
        return {(answer.status_code, answer.json()["detail"]) for answer in answers}

    assert problems() == {(409, "This world has no chapters yet.")}
    state.chapters.append(Chapter(1, "Lost", "lost.md"))
    save_world(cfg.slug, cfg, state)
    assert problems() == {(409, "The file of chapter 1 could not be read.")}
    (base / "chapters/lost.md").write_bytes(b"Caf\xe9")
    assert problems() == {(409, "The file of chapter 1 could not be read.")}
    (base / "chapters/lost.md").write_text("Found.", encoding="utf-8")
    assert client.get("/api/worlds/harbor/export").status_code == 204
    assert client.get("/api/worlds/harbor/export/pdf").status_code == 422
    assert client.get("/api/worlds/nowhere/export/epub").status_code == 404


@pytest.mark.parametrize("damage", [b"", b"not a picture", None])
def test_a_damaged_picture_is_left_out(illustrated_world, damage):
    scene = illustrated_world[2] / "media/scenes/scene-2.png"
    scene.write_bytes(scene.read_bytes()[:150] if damage is None else damage)
    epub, _ = _open_epub()
    assert "book/chapter-0002.jpg" not in epub.namelist()
    assert _close(_top_color(epub.read("book/cover.jpg")), RED)


def test_no_text_gets_lost(illustrated_world):
    cfg, state, base = illustrated_world
    countdown = " ".join(f"{number}." for number in range(40, 0, -1))
    text = f"## The Letter\n\n{countdown} Go.\n\n    Dear Mara,\n    come home&#12;.\n\nShe burned it."
    (base / "chapters/chapter-1.md").write_text(text, encoding="utf-8")
    state.chapters[0].title = "Chapter 1"
    save_world(cfg.slug, cfg, state)
    _, pages = _open_epub()
    for page in (pages["book/chapter-0001.xhtml"], _download("html").text):
        for part in (">Chapter 1</h2>", "<h3>The Letter</h3>", "Go.", "Dear Mara,\ncome home.", "<p>She burned it.</p>"):
            assert part in page
    ET.fromstring(pages["book/chapter-0001.xhtml"])


def test_the_packaged_app_has_the_font():
    spec = (Path(__file__).parent.parent / "LivingStoryworld.spec").read_text(encoding="utf-8")
    assert f"('{TITLE_FONT.parent.relative_to(Path.cwd()).as_posix()}'" in spec


@pytest.mark.parametrize(
    "title,printed",
    [
        ("Sea‑Glass", "Sea-Glass"),
        ("Salt 🌊️", "Salt"),
        ("Café", "Café"),
        ("The​ Fog", "The Fog"),
        ("Прилив", ""),
    ],
)
def test_covers_leave_out_only_what_the_font_lacks(title, printed):
    assert draw_cover(title, None) == draw_cover(printed, None)
    assert (draw_cover(title, None) == draw_cover("", None)) is not bool(printed)


def test_covers_fit_any_title():
    picture = Image.new("RGB", (640, 360), RED)
    plain, titled, foreign = (
        Image.open(BytesIO(draw_cover(title, picture))).convert("RGB") for title in ("I", "Word " * 60, "\u6f6e\u6c50")
    )
    assert plain.size == titled.size == foreign.size == (WIDTH, HEIGHT)
    # The font has no Chinese characters, so the picture fills that cover.
    assert _close(foreign.getpixel((WIDTH // 2, HEIGHT - PANEL // 2)), RED)
    assert not _close(plain.getpixel((WIDTH - 20, HEIGHT - PANEL // 2)), RED)
    background = titled.getpixel((20, HEIGHT - 20))
    edges = [titled.getpixel((x, y)) for x in (20, WIDTH - 20) for y in range(HEIGHT - PANEL + 20, HEIGHT, 10)]
    assert all(_close(pixel, background) for pixel in edges)


def test_the_command_line_writes_the_book(illustrated_world, tmp_path, monkeypatch):
    from living_storyworld.cli import main

    monkeypatch.chdir(tmp_path)
    main(["export", "--world", "harbor"])
    assert zipfile.is_zipfile(tmp_path / "Salt & Iron 1.epub")
    main(["export", "--world", "harbor", "--output", "new/book.html"])
    assert (tmp_path / "new/book.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    main(["export", "--world", "harbor", "--format", "html", "--output", "book"])
    assert (tmp_path / "book").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
