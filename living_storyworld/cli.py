"""The command line. It uses the same worlds and settings as the app."""

from __future__ import annotations

import argparse
import dataclasses
import io
import os
import random
import sys
from getpass import getpass
from pathlib import Path
from typing import Optional

from .book import FORMATS, export_book, file_name, read_book
from .config import STYLE_PACKS
from .exceptions import LivingStoryworldError
from .generator import ChapterNotSavedError, generate_chapter, resolve_image_model, resolve_text_model
from .image import redraw
from .models import Chapter
from .presets import PRESETS
from .providers.catalog import IMAGE_PROVIDERS, TEXT_PROVIDERS, default_model
from .settings import API_KEYS, UserSettings, get_available_text_providers, load_user_settings, save_user_settings
from .storage import WorldLock, get_current_world, set_current_world, slugify, validate_slug, world_folders
from .world import DamagedWorldError, init_world, load_world, save_world

COMMAND = "python -m living_storyworld"


def _find_world(slug: Optional[str]) -> str:
    """The folder name of the given world, or else of the current one."""
    slug = slug or get_current_world()
    if not slug:
        raise SystemExit(f"Which world? Add --world, or choose one for every command: {COMMAND} use WORLD")
    usable = _worlds()
    if slug in usable:
        return slug
    if slug in {folder.name for folder in world_folders()}:
        raise SystemExit(
            f'The folder "{slug}" can\'t be opened. Give it a name with only small letters, numbers and hyphens, '
            f"such as {slugify(slug[:80])}"
        )
    # Windows would also find it with other capitals, but nothing else would.
    raise SystemExit(f'There is no world "{slug}". Your worlds: {", ".join(usable) or "none yet"}')


def _worlds() -> list[str]:
    return sorted(folder.name for folder in world_folders() if _can_be_opened(folder.name))


def _can_be_opened(folder: str) -> bool:
    try:
        return bool(validate_slug(folder))
    except ValueError:
        return False


def cmd_init(args: argparse.Namespace) -> None:
    try:
        slug = init_world(
            args.title,
            args.theme,
            args.style,
            args.slug,
            image_model=args.image_model,
            preset=args.preset,
            enable_choices=args.choices,
        )
    except FileExistsError:
        raise SystemExit(f'There is or was a world "{args.slug}". Choose another --slug.')
    except ValueError as exc:
        raise SystemExit(str(exc))
    print(f"Created {slug}{', which is now the current world' if get_current_world() == slug else ''}")


def cmd_use(args: argparse.Namespace) -> None:
    slug = _find_world(args.slug)
    load_world(slug)
    set_current_world(slug)
    print(f"The current world is now {slug}")


def cmd_chapter(args: argparse.Namespace) -> None:
    slug = _find_world(args.world)
    settings = load_user_settings()
    if not get_available_text_providers(settings):
        raise SystemExit(
            f"{TEXT_PROVIDERS[settings.text_provider]['name']} needs an API key: "
            f"{COMMAND} setup --text-provider {settings.text_provider}"
        )
    with WorldLock(slug):
        _write_chapter(slug, args, settings)


def _write_chapter(slug: str, args: argparse.Namespace, settings: UserSettings) -> None:
    cfg, state, dirs = load_world(slug)
    if state.chapters:
        _choose(state.chapters[-1], args.choice, needed=cfg.enable_choices)
    elif (args.choice or "random").lower() != "random":
        raise SystemExit("There is nothing to choose before the first chapter. Use --focus instead.")

    chapter = generate_chapter(
        dirs["base"],
        dataclasses.replace(cfg, preset=args.preset or cfg.preset),
        state,
        focus=args.focus,
        settings=settings,
    )
    file = dirs["chapters"] / chapter.filename
    try:
        save_world(slug, cfg, state, dirs)
    except OSError as exc:
        raise ChapterNotSavedError(chapter.number, exc, "", file) from exc
    print(f"Wrote chapter {chapter.number}: {chapter.title} ({file})")
    if chapter.choices:
        print(_list_choices(chapter))

    if not args.no_images and settings.image_provider != "none" and chapter.image_prompt:
        picture = redraw(slug, cfg, state, dirs, settings, chapter.number)
        print(f"Drew its picture ({picture.image_path})")


def _choose(chapter: Chapter, choice: Optional[str], needed: bool) -> None:
    """Record what happens after a chapter, or stop if that is still open."""
    if choice is None:
        if needed and chapter.choices and not chapter.chosen:
            raise SystemExit(
                f"{_list_choices(chapter)}\nAdd --choice with a number, with random, or with your own words in quotes."
            )
        return
    at_random = choice.lower() == "random"
    if at_random and not chapter.choices:
        return
    picked = str(random.randint(1, len(chapter.choices))) if at_random else choice.strip()
    chapter.selected_choice_id = chapter.own_choice = None
    if any(character.isalpha() for character in picked):
        chapter.own_choice = picked
    elif picked.isdecimal() and 1 <= int(picked) <= len(chapter.choices):
        chapter.selected_choice_id = chapter.choices[int(picked) - 1].id
    else:
        raise SystemExit(f'Chapter {chapter.number} has no choice "{picked}".')
    if chapter.chosen:
        print(f"Next: {chapter.chosen.text}")


def _list_choices(chapter: Chapter) -> str:
    choices = (f"  {number}. {choice.text}" for number, choice in enumerate(chapter.choices, 1))
    return "\n".join([f"What happens after chapter {chapter.number}?", *choices])


def cmd_image(args: argparse.Namespace) -> None:
    slug = _find_world(args.world)
    if not args.prompt and args.chapter is None:
        raise SystemExit("Add --chapter to draw a chapter's scene again, or --prompt to draw something else.")
    with WorldLock(slug):
        cfg, state, dirs = load_world(slug)
        picture = redraw(slug, cfg, state, dirs, load_user_settings(), args.chapter, args.prompt)
    print(f"Drew {picture.image_path}")


def cmd_info(args: argparse.Namespace) -> None:
    if not args.world and not get_current_world():
        print("Worlds:", ", ".join(_worlds()) or "none yet")
        return
    slug = _find_world(args.world)
    cfg, state, dirs = load_world(slug)
    settings = load_user_settings()
    for label, value in {
        "Title": cfg.title,
        "Folder": dirs["base"],
        "Theme": cfg.theme,
        "Story type": cfg.preset,
        "Art style": cfg.style_pack,
        "Text model": resolve_text_model(cfg, settings) or "automatic",
        "Image model": resolve_image_model(cfg, settings) or "automatic",
        "Choices": "on" if cfg.enable_choices else "off",
        "Chapters": len(state.chapters),
    }.items():
        print(f"{label + ':':<13}{value}")


def cmd_export(args: argparse.Namespace) -> None:
    slug = _find_world(args.world)
    cfg, state, dirs = load_world(slug)
    ending = Path(args.output or "").suffix[1:].lower()
    kind = args.format or (ending if ending in FORMATS else "epub")
    path = Path(args.output or file_name(cfg.title, kind))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(export_book(read_book(dirs["base"], cfg, state), kind))
    print(f"Saved {path}")


def cmd_setup(args: argparse.Namespace) -> None:
    s = load_user_settings()
    if args.text_provider:
        _ask_for_key(s, args.text_provider, TEXT_PROVIDERS)
        if args.text_provider != s.text_provider:
            s.text_provider, s.default_text_model = args.text_provider, default_model(args.text_provider)
    if args.image_provider:
        # One OpenAI key does both.
        if args.image_provider != args.text_provider:
            _ask_for_key(s, args.image_provider, IMAGE_PROVIDERS)
        if args.image_provider != s.image_provider:
            s.image_provider, s.default_image_model = args.image_provider, default_model(args.image_provider, "image")
    s.default_text_model = args.text_model or s.default_text_model
    s.default_image_model = args.image_model or s.default_image_model
    s.default_style_pack = args.style or s.default_style_pack
    s.default_preset = args.preset or s.default_preset
    if any(value for name, value in vars(args).items() if name not in {"cmd", "func"}):
        save_user_settings(s)
    for label, value in {
        "Writing": TEXT_PROVIDERS[s.text_provider]["name"],
        "Text model": s.default_text_model or "automatic",
        "Illustrations": IMAGE_PROVIDERS[s.image_provider]["name"],
        "Image model": s.default_image_model or "automatic",
        "Story type": s.default_preset,
        "Art style": s.default_style_pack,
    }.items():
        print(f"{label + ':':<15}{value}")


def _ask_for_key(s: UserSettings, provider: str, catalog: dict) -> None:
    # A local server rarely has one. It can be saved in the app.
    if provider not in API_KEYS or provider == "local":
        return
    setting, variable = API_KEYS[provider]
    name = catalog[provider]["name"]
    if os.environ.get(variable):
        print(f"The {name} key comes from {variable}")
        return
    saved = getattr(s, setting)
    key = getpass(f"{name} API key{' (press Enter to keep the saved one)' if saved else ''}: ").strip()
    if not key and not saved:
        raise SystemExit(f"{name} needs an API key. Nothing was changed.")
    setattr(s, setting, key or saved)


def cmd_web(args: argparse.Namespace) -> None:
    import webbrowser
    from threading import Thread

    from .server import HOST, Server, listen

    # Not localhost, which can lead to another program that uses the port with IPv6.
    url = f"http://{HOST}:{args.port}"
    try:
        listener = listen(args.port)
    except OSError:
        raise SystemExit(
            f"Port {args.port} is in use, perhaps by another copy of the app. Choose another one with --port."
        )

    def open_browser() -> None:
        if not args.no_browser:
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    print(f"Starting the app at {url}. Press Ctrl+C to stop it.")
    print("Only this computer can open it. It has no login, so don't put it on the internet.\n")

    server = Server(open_browser, log_level="info")
    try:
        server.run([listener])
    except KeyboardInterrupt:
        pass
    if not server.started:
        raise SystemExit(3)


def cmd_desktop(args: argparse.Namespace) -> None:
    from .desktop import launch_desktop

    launch_desktop(port=args.port)


def _text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("it can't be empty")
    return value.strip()


def _port(value: str) -> int:
    if not value.isdecimal() or not 1 <= int(value) <= 65535:
        raise argparse.ArgumentTypeError("choose a number from 1 to 65535")
    return int(value)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=COMMAND, description="Living Storyworld. Opens the web app when no command is given."
    )
    commands = parser.add_subparsers(dest="cmd", metavar="COMMAND")
    world = argparse.ArgumentParser(add_help=False)
    world.add_argument("--world", help="its folder name (default: the current world)")
    port = argparse.ArgumentParser(add_help=False)
    port.add_argument("--port", type=_port, default=8001, help="default: 8001")

    init = commands.add_parser("init", help="create a world and make it the current one")
    init.add_argument("--title", required=True, type=_text)
    init.add_argument("--theme", required=True, type=_text, help="what the world is about")
    init.add_argument("--slug", help="its folder name (default: made from the title)")
    init.add_argument("--preset", choices=list(PRESETS), help="story type (default: the one in Settings)")
    init.add_argument("--style", choices=list(STYLE_PACKS), help="art style (default: the one in Settings)")
    init.add_argument("--image-model", help="default: the one in Settings")
    init.add_argument(
        "--choices",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="whether chapters end with a choice of what happens next (default: yes)",
    )
    init.set_defaults(func=cmd_init)

    use = commands.add_parser("use", help="choose the current world")
    use.add_argument("slug", metavar="WORLD", help="its folder name")
    use.set_defaults(func=cmd_use)

    info = commands.add_parser("info", parents=[world], help="show a world, or list them if none is current")
    info.set_defaults(func=cmd_info)

    chapter = commands.add_parser("chapter", parents=[world], help="write the next chapter")
    chapter.add_argument(
        "--choice",
        type=_text,
        help="what happens after the last chapter: the number of a choice, random, or your own words",
    )
    chapter.add_argument("--focus", help="a person, place or goal for this chapter")
    chapter.add_argument("--preset", choices=list(PRESETS), help="story type for this chapter (default: the world's)")
    chapter.add_argument("--no-images", action="store_true", help="don't draw a picture")
    chapter.set_defaults(func=cmd_chapter)

    image = commands.add_parser("image", parents=[world], help="draw a picture")
    image.add_argument("kind", choices=["scene"])
    image.add_argument("--chapter", type=int, help="the chapter that gets the picture")
    image.add_argument("--prompt", type=_text, help="what to draw (default: the chapter's scene)")
    image.set_defaults(func=cmd_image)

    export = commands.add_parser("export", parents=[world], help="save a world as an EPUB or a web page")
    export.add_argument("--format", choices=list(FORMATS), help="default: from the ending of --output, or epub")
    export.add_argument("--output", help="file to write (default: named after the title)")
    export.set_defaults(func=cmd_export)

    setup = commands.add_parser("setup", help="show or change what writes and draws, and how new worlds start")
    setup.add_argument("--text-provider", choices=list(TEXT_PROVIDERS), help="asks for its API key if it needs one")
    setup.add_argument("--text-model")
    setup.add_argument("--image-provider", choices=list(IMAGE_PROVIDERS), help="asks for its API key if it needs one")
    setup.add_argument("--image-model")
    setup.add_argument("--preset", choices=list(PRESETS), help="story type of new worlds")
    setup.add_argument("--style", choices=list(STYLE_PACKS), help="art style of new worlds")
    setup.set_defaults(func=cmd_setup)

    web = commands.add_parser("web", parents=[port], help="open the app in the browser")
    web.add_argument("--no-browser", action="store_true", help="only start it")
    web.set_defaults(func=cmd_web)

    desktop = commands.add_parser("desktop", parents=[port], help="open the app in a window of its own")
    desktop.set_defaults(func=cmd_desktop)
    return parser


def main(argv: Optional[list[str]] = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        # Output that goes to a file or another program may not have every letter of a title.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args((sys.argv[1:] if argv is None else argv) or ["web"])
    try:
        args.func(args)
    except DamagedWorldError as exc:
        raise SystemExit(f"This world can't be opened. {exc.explain()}") from exc
    except LivingStoryworldError as exc:
        if isinstance(exc, ChapterNotSavedError):
            print(exc.chapter)
        raise SystemExit(exc.explain()) from exc
    except OSError as exc:
        raise SystemExit(str(exc)) from exc
    except (EOFError, KeyboardInterrupt):
        raise SystemExit(130)


if __name__ == "__main__":
    main()
