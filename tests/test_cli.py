import pytest


def test_empty_world_can_be_exported(stored_world):
    from argparse import Namespace

    from living_storyworld.cli import cmd_build

    cfg, _, base = stored_world
    cmd_build(Namespace(world=cfg.slug))
    assert "Harbor" in (base / "web" / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "configured,override,expected",
    [
        ("workflow", None, ""),
        ("workflow", "gpt-image-1-mini", "gpt-image-1-mini"),
    ],
)
def test_cli_init_follows_settings_unless_an_image_model_is_given(
    stored_world, monkeypatch, configured, override, expected
):
    from living_storyworld.cli import main
    from living_storyworld.settings import UserSettings
    from living_storyworld.world import load_world

    monkeypatch.setattr(
        "living_storyworld.world.load_user_settings",
        lambda: UserSettings(default_image_model=configured),
    )
    args = ["init", "--title", "CLI world", "--theme", "A clockmaker's workshop"]
    if override is not None:
        args += ["--image-model", override]
    main(args)
    config, _, _ = load_world("cli-world")
    assert config.image_model == expected


def test_cli_chapter_uses_its_preset_and_focus_without_changing_the_world(
    stored_world, monkeypatch
):
    from living_storyworld.cli import main
    from living_storyworld.presets import PRESETS
    from living_storyworld.providers.text import TextGenerationResult
    from living_storyworld.settings import UserSettings
    from living_storyworld.world import load_world

    prompts = []

    def write(messages, *args, **kwargs):
        prompts.append("\n".join(message["content"] for message in messages))
        return TextGenerationResult("# The Gate\nA story.", "ollama", "test-model", 0.0)

    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: UserSettings())
    monkeypatch.setattr("living_storyworld.generator.ask", write)
    main(["chapter", "--world", "harbor", "--preset", "gothic-horror", "--focus", "the lighthouse"])
    assert PRESETS["gothic-horror"].text_instructions in prompts[0]
    assert "the lighthouse" in prompts[0]
    config, state, _ = load_world("harbor")
    assert config.preset == "cozy-adventure"
    assert len(state.chapters) == 1


@pytest.mark.parametrize("image_provider", ["none", "comfyui"])
def test_cli_chapter_respects_illustration_settings(stored_world, monkeypatch, image_provider):
    from living_storyworld.cli import main
    from living_storyworld.models import Chapter
    from living_storyworld.providers.image import ImageGenerationResult
    from living_storyworld.settings import UserSettings
    from living_storyworld.world import load_world

    drawn = []

    def write(base, config, state, focus=None):
        chapter = Chapter(number=1, title="The Clock", filename="chapter-0001.md", scene_prompt="A clock")
        state.chapters.append(chapter)
        return chapter

    def draw(base, model, style, prompt, **kwargs):
        drawn.append((model, prompt))
        return ImageGenerationResult(base / "media" / "scenes" / "scene-0001.png", image_provider, model, None)

    settings = UserSettings(image_provider=image_provider, default_image_model="workflow")
    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: settings)
    monkeypatch.setattr("living_storyworld.cli.generate_chapter", write)
    monkeypatch.setattr("living_storyworld.cli.generate_scene_result", draw)
    main(["chapter", "--world", "harbor"])

    _, state, _ = load_world("harbor")
    if image_provider == "none":
        assert drawn == []
        assert not state.chapters[0].scene_filename
    else:
        assert drawn == [("workflow", "A clock")]
        assert state.chapters[0].scene_filename == "scene-0001.png"


def test_the_web_app_opens_when_no_command_is_given(monkeypatch):
    from unittest.mock import Mock

    from living_storyworld.cli import main

    run = Mock()
    monkeypatch.setattr("uvicorn.run", run)
    monkeypatch.setattr("threading.Timer", Mock())
    main([])
    assert run.call_args.args == ("living_storyworld.webapp:app",)
