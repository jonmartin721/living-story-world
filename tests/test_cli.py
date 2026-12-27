import pytest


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
    for prompt in prompts[:2]:
        assert PRESETS["gothic-horror"].direction in prompt
        assert "the lighthouse" in prompt
    config, state, _ = load_world("harbor")
    assert config.preset == "cozy-adventure"
    assert len(state.chapters) == 1


@pytest.mark.parametrize("command", [["chapter"], ["tick"], ["image", "scene", "--prompt", "A boat"]])
def test_cli_leaves_a_world_alone_while_the_app_changes_it(stored_world, monkeypatch, command):
    from living_storyworld.cli import main
    from living_storyworld.settings import UserSettings
    from living_storyworld.storage import WorldLock

    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: UserSettings())
    with WorldLock("harbor"), pytest.raises(SystemExit, match="Another program is changing this world"):
        main([*command, "--world", "harbor"])


@pytest.mark.parametrize("image_provider", ["none", "comfyui"])
def test_cli_chapter_respects_illustration_settings(stored_world, monkeypatch, image_provider):
    from living_storyworld.cli import main
    from living_storyworld.models import Chapter
    from living_storyworld.providers.image import ImageGenerationResult
    from living_storyworld.settings import UserSettings
    from living_storyworld.world import load_world

    drawn = []

    def write(base, config, state, focus, settings):
        chapter = Chapter(number=1, title="The Clock", filename="chapter-0001.md", scene_prompt="A clock")
        state.chapters.append(chapter)
        return chapter

    def draw(base, model, style, prompt, state, settings, number):
        drawn.append((model, prompt))
        return ImageGenerationResult(base / "media" / "scenes" / "scene-0001.png", image_provider, model, None)

    settings = UserSettings(image_provider=image_provider, default_image_model="workflow")
    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: settings)
    monkeypatch.setattr("living_storyworld.cli.generate_chapter", write)
    monkeypatch.setattr("living_storyworld.cli.illustrate", draw)
    main(["chapter", "--world", "harbor"])

    _, state, _ = load_world("harbor")
    if image_provider == "none":
        assert drawn == []
        assert not state.chapters[0].scene_filename
    else:
        assert drawn == [("workflow", "A clock")]
        assert state.chapters[0].scene_filename == "scene-0001.png"


def test_the_web_app_opens_when_no_command_is_given(monkeypatch):
    from queue import Queue

    from living_storyworld.cli import main
    from living_storyworld.server import Server

    opened = Queue()

    def run(server, sockets):
        assert sockets == ["port 8001"] and opened.empty()
        server.started = True
        server._on_start()

    monkeypatch.setattr("living_storyworld.server.listen", lambda port: f"port {port}")
    monkeypatch.setattr(Server, "run", run)
    monkeypatch.setattr("webbrowser.open", opened.put)
    main([])
    assert opened.get(timeout=5) == "http://localhost:8001"
