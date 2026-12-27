from __future__ import annotations

import argparse
import dataclasses
import os
import random
import sys
from getpass import getpass
from pathlib import Path
from typing import Optional

from rich import print

from .book import FORMATS, export_book, file_name, read_book
from .config import STYLE_PACKS
from .exceptions import LivingStoryworldError, describe_error
from .generator import generate_chapter, resolve_image_model, resolve_text_model
from .image import illustrate
from .presets import PRESETS
from .settings import (
    UserSettings,
    get_available_text_providers,
    load_user_settings,
    save_user_settings,
)
from .storage import WORLDS_DIR, WorldLock, free_slug, get_current_world, set_current_world, world_folders
from .world import init_world, load_world, save_world, tick_world


def cmd_init(args: argparse.Namespace) -> None:
    slug = args.slug or free_slug(args.title)
    style = args.style if args.style in STYLE_PACKS else "storybook-ink"
    image_model = getattr(args, "image_model", None)
    init_world(args.title, args.theme, style, slug, image_model=image_model)
    print(
        f"[bold green]Initialized[/] world '[cyan]{args.title}[/]' at [magenta]worlds/{slug}[/]"
    )
    if image_model:
        print(f"[dim]Image model: {image_model}[/]")


def cmd_use(args: argparse.Namespace) -> None:
    if not (WORLDS_DIR / args.slug).exists():
        raise SystemExit(f"[red]World not found:[/] {args.slug}")
    set_current_world(args.slug)
    print(f"Current world set to: [cyan]{args.slug}[/]")


def cmd_tick(args: argparse.Namespace) -> None:
    slug = args.world or get_current_world()
    if not slug:
        raise SystemExit(
            "[yellow]No world chosen.[/] Use --world or `story use <slug>`. "
        )
    with WorldLock(slug):
        n = tick_world(slug)
    print(f"Ticked world '[cyan]{slug}[/]' to tick=[bold]{n}[/]")


def cmd_chapter(args: argparse.Namespace) -> None:
    slug = args.world or get_current_world()
    if not slug:
        raise SystemExit(
            "[yellow]No world chosen.[/] Use --world or `story use <slug>`. "
        )
    settings = load_user_settings()
    if not get_available_text_providers(settings):
        print(
            "[red]No text providers configured.[/] Add an API key in `story setup` or Settings."
        )
        raise SystemExit(2)
    with WorldLock(slug):
        _write_chapter(slug, args, settings)


def _write_chapter(slug: str, args: argparse.Namespace, settings: UserSettings) -> None:
    cfg, state, dirs = load_world(slug)

    previous = state.chapters[-1] if state.chapters else None
    if cfg.enable_choices and previous and previous.choices and not previous.chosen:
        choice = random.choice(previous.choices)
        previous.selected_choice_id = choice.id
        print(f"[yellow]No choice was made for chapter {previous.number}.[/] Continuing with: {choice.text}")

    ch = generate_chapter(
        dirs["base"],
        dataclasses.replace(cfg, preset=args.preset or cfg.preset),
        state,
        focus=args.focus,
        settings=settings,
    )

    save_world(slug, cfg, state, dirs)
    print(
        f"Wrote chapter [bold]{ch.number}[/]: [white]{ch.title}[/] -> [blue]{ch.filename}[/]"
    )

    if not args.no_images and settings.image_provider != "none" and (ch.image_prompt or ch.scene_prompt):
        _draw_scene(slug, cfg, state, dirs, settings, ch.image_prompt or ch.scene_prompt or "", ch.number)


def _draw_scene(slug, cfg, state, dirs, settings: UserSettings, scene: str, chapter_num: Optional[int]) -> None:
    model = resolve_image_model(cfg, settings)
    try:
        result = illustrate(dirs["base"], model, cfg.style_pack, scene, state, settings, chapter_num)
        for chapter in state.chapters:
            if chapter.number == chapter_num:
                chapter.scene_filename = result.image_path.relative_to(dirs["base"] / "media" / "scenes").as_posix()
                chapter.image_model_used = result.model
    finally:
        # Portraits that were finished are kept even if the scene was not.
        save_world(slug, cfg, state, dirs)
    print(f"Generated scene image -> [green]{result.image_path.relative_to(dirs['base'])}[/]")


def cmd_image(args: argparse.Namespace) -> None:
    slug = args.world or get_current_world()
    if not slug:
        raise SystemExit(
            "[yellow]No world chosen.[/] Use --world or `story use <slug>`. "
        )
    if args.kind == "scene":
        if not args.prompt and args.chapter is None:
            raise SystemExit(
                "[yellow]Provide --prompt or --chapter[/] to render a scene."
            )
        with WorldLock(slug):
            _redraw_scene(slug, args)
    else:
        raise SystemExit("[yellow]Only 'scene' images are implemented in MVP.[/]")


def _redraw_scene(slug: str, args: argparse.Namespace) -> None:
    cfg, state, dirs = load_world(slug)
    prompt = args.prompt
    chap_num = args.chapter
    if chap_num is not None and not prompt:
        # Try to pull from chapter record
        for c in state.chapters:
            if c.number == chap_num:
                prompt = c.image_prompt or c.scene_prompt
                break
    if not prompt:
        raise SystemExit("[yellow]No prompt found[/] for the requested chapter.")
    _draw_scene(slug, cfg, state, dirs, load_user_settings(), prompt, chap_num)


def cmd_info(args: argparse.Namespace) -> None:
    slug = args.world or get_current_world()
    if not slug:
        worlds = [folder.name for folder in world_folders()]
        print("[bold]Worlds:[/] ", ", ".join(worlds) or "(none)")
        current = get_current_world()
        if current:
            print("[bold]Current:[/] ", current)
        return
    cfg, state, dirs = load_world(slug)
    settings = load_user_settings()
    text_model, image_model = resolve_text_model(cfg, settings), resolve_image_model(cfg, settings)
    print(
        f"[bold]Title[/]: {cfg.title} | [bold]Slug[/]: {cfg.slug} | [bold]Theme[/]: {cfg.theme}"
    )
    print(
        f"[bold]Style[/]: {cfg.style_pack} | [bold]Text[/]: {text_model or 'automatic'} | [bold]Image[/]: {image_model or 'automatic'}"
    )
    print(f"[bold]Ticks[/]: {state.tick} | [bold]Chapters[/]: {len(state.chapters)}")


def cmd_export(args: argparse.Namespace) -> None:
    slug = args.world or get_current_world()
    if not slug:
        raise SystemExit("[yellow]No world chosen.[/] Use --world or `story use <slug>`. ")
    cfg, state, dirs = load_world(slug)
    ending = Path(args.output or "").suffix[1:].lower()
    kind = args.format or (ending if ending in FORMATS else "epub")
    path = Path(args.output or file_name(cfg.title, kind))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(export_book(read_book(dirs["base"], cfg, state), kind))
    print(f"Exported -> [green]{path}[/]")


def cmd_setup(args: argparse.Namespace) -> None:
    s = load_user_settings()
    print("[bold]Living Storyworld Setup[/]")
    if os.environ.get("OPENAI_API_KEY"):
        print("Found OPENAI_API_KEY in environment. [green]Great![/]")
        s.openai_api_key = os.environ["OPENAI_API_KEY"]
    else:
        if s.openai_api_key:
            print("A saved API key already exists. Press Enter to keep it.")
        key = getpass("OpenAI API Key: ")
        if key.strip():
            s.openai_api_key = key.strip()
            os.environ["OPENAI_API_KEY"] = s.openai_api_key
            print("Saved API key to user settings.")
        elif not s.openai_api_key:
            print(
                "[yellow]No key provided.[/] You can set it later with `story setup` or env var."
            )
    # Defaults
    if args.style and args.style in STYLE_PACKS:
        s.default_style_pack = args.style
    if args.preset and args.preset in PRESETS:
        s.default_preset = args.preset
    save_user_settings(s)
    print(
        f"Default style: [cyan]{s.default_style_pack}[/] | Default preset: [cyan]{s.default_preset}[/]"
    )


def main(argv: Optional[list[str]] = None) -> None:
    p = argparse.ArgumentParser(
        prog="story",
        description="Living Storyworld CLI (opens the web app when no command is given)",
    )
    sub = p.add_subparsers(dest="cmd", required=False)

    sp = sub.add_parser("init", help="Create a new storyworld")
    sp.add_argument("--title", required=True)
    sp.add_argument(
        "--theme", required=True, help="A short phrase describing the world's theme"
    )
    sp.add_argument(
        "--style", choices=list(STYLE_PACKS.keys()), default="storybook-ink"
    )
    sp.add_argument(
        "--image-model",
        help="Image model for the configured provider (uses the Settings default when omitted)",
    )
    sp.add_argument("--slug", help="Directory name for the world")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("use", help="Set the current world by slug")
    sp.add_argument("slug")
    sp.set_defaults(func=cmd_use)

    sp = sub.add_parser("info", help="Show world info or list worlds")
    sp.add_argument("--world", help="Slug to inspect (optional)")
    sp.set_defaults(func=cmd_info)

    sp = sub.add_parser("tick", help="Advance the world simulation tick")
    sp.add_argument("--world", help="World slug (optional; defaults to current)")
    sp.set_defaults(func=cmd_tick)

    sp = sub.add_parser("chapter", help="Generate the next chapter")
    sp.add_argument("--world", help="World slug (optional; defaults to current)")
    sp.add_argument("--focus", help="What this chapter should focus on (character, place or goal)")
    sp.add_argument(
        "--preset",
        choices=list(PRESETS.keys()),
        default=None,
        help="Narrative preset for this chapter (defaults to the world's)",
    )
    sp.add_argument(
        "--no-images", action="store_true", help="Do not auto-generate a scene image"
    )
    sp.set_defaults(func=cmd_chapter)

    sp = sub.add_parser("image", help="Generate images (MVP: scene)")
    sp.add_argument("kind", choices=["scene"])  # future: character, item
    sp.add_argument("--world", help="World slug (optional; defaults to current)")
    sp.add_argument(
        "--chapter", type=int, help="Chapter number (to reuse its scene prompt)"
    )
    sp.add_argument("--prompt", help="Explicit prompt override")
    sp.set_defaults(func=cmd_image)

    sp = sub.add_parser("export", help="Save a world as an EPUB or a web page")
    sp.add_argument("--world", help="World slug (optional; defaults to current)")
    sp.add_argument("--format", choices=list(FORMATS), help="Defaults to the ending of --output, or epub")
    sp.add_argument("--output", help="File to write (optional; defaults to the title)")
    sp.set_defaults(func=cmd_export)

    sp = sub.add_parser("setup", help="Configure API key and defaults")
    sp.add_argument("--style", choices=list(STYLE_PACKS.keys()))
    sp.add_argument("--preset", choices=list(PRESETS.keys()))
    sp.set_defaults(func=cmd_setup)

    sp = sub.add_parser("web", help="Launch the web interface")
    sp.add_argument(
        "--port",
        type=int,
        default=8001,
        help="Port to run the server on (default: 8001)",
    )
    sp.add_argument(
        "--no-browser", action="store_true", help="Don't open browser automatically"
    )

    def _web(args: argparse.Namespace) -> None:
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

        print(f"[bold green]Starting web server at {url}[/]")
        print("[dim]Press Ctrl+C to stop[/]")
        print()
        print("[yellow]SECURITY:[/] This server binds to localhost only (127.0.0.1)")
        print(
            "[yellow]Do NOT expose this to the internet without adding authentication[/]"
        )
        print()

        server = Server(open_browser, log_level="info")
        try:
            server.run([listener])
        except KeyboardInterrupt:
            pass
        if not server.started:
            raise SystemExit(3)

    sp.set_defaults(func=_web)

    sp = sub.add_parser("desktop", help="Launch the desktop application")
    sp.add_argument(
        "--port",
        type=int,
        default=8001,
        help="Port to run the server on (default: 8001)",
    )

    def _desktop(args: argparse.Namespace) -> None:
        from living_storyworld.desktop import launch_desktop

        launch_desktop(port=args.port)

    sp.set_defaults(func=_desktop)

    args = p.parse_args((sys.argv[1:] if argv is None else argv) or ["web"])
    try:
        args.func(args)
    except LivingStoryworldError as exc:
        raise SystemExit(describe_error(exc, "")) from exc


if __name__ == "__main__":
    main()
