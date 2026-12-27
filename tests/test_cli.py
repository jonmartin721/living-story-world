import json
import shutil
from unittest.mock import patch

import pytest

from living_storyworld.cli import main
from living_storyworld.models import Chapter, ChapterNotes, Choice, GeneratedChapterDraft
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.settings import UserSettings, load_user_settings, save_user_settings
from living_storyworld.storage import get_current_world, set_current_world
from living_storyworld.world import load_world, save_world


@pytest.fixture
def saved_settings(tmp_path, monkeypatch):
    """What the command line reads and saves. The current world is harbor."""
    monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr("living_storyworld.world.load_user_settings", load_user_settings)
    return tmp_path / "config.json"


@pytest.fixture
def harbor(stored_world, saved_settings):
    set_current_world("harbor")
    cfg, state, base = stored_world
    cfg.enable_choices = True
    state.chapters.append(
        Chapter(
            number=1,
            title="The Gate",
            filename="chapter-0001.md",
            image_prompt="A gate",
            choices=[Choice(id="open", text="Open [it]"), Choice(id="wait", text="Wait")],
        )
    )
    state.next_chapter = 2
    save_world("harbor", cfg, state)
    return base


@pytest.fixture
def writer(monkeypatch):
    """Writes chapters without a model. Returns the state it was given each time."""
    before = []

    def write(base, config, state, focus, settings):
        before.append(state.chapters[-1])
        chapter = Chapter(number=state.next_chapter, title="Next", filename="next.md", scene_filename="")
        state.chapters.append(chapter)
        return chapter

    monkeypatch.setattr("living_storyworld.cli.generate_chapter", write)
    return before


@pytest.fixture
def painter(monkeypatch):
    """Draws pictures without a service. Returns what it was asked to draw."""
    drawn = []

    def draw(base, model, style, prompt, state, settings, number):
        drawn.append(prompt)
        picture = base / "media" / "scenes" / f"scene-{len(drawn)}.png"
        picture.write_bytes(b"picture")
        return ImageGenerationResult(picture, "comfyui", f"model {len(drawn)}", None)

    monkeypatch.setattr("living_storyworld.image.illustrate", draw)
    return drawn


def test_a_new_world_starts_as_settings_say(stored_world, saved_settings):
    save_user_settings(UserSettings(default_style_pack="linocut", default_preset="noir-mystery"))
    main(["init", "--title", "Blue Door", "--theme", "A locked room"])
    config, _, _ = load_world("blue-door")
    assert (config.style_pack, config.preset, config.enable_choices) == ("linocut", "noir-mystery", True)
    main(["init", "--title", "Red Door", "--theme", "A room", "--style", "gouache", "--no-choices"])
    config, _, _ = load_world("red-door")
    assert (config.style_pack, config.enable_choices) == ("gouache", False)
    assert get_current_world() == "red-door"


@pytest.mark.parametrize(
    "command, reason",
    [
        (["init", "--title", "Harbor", "--theme", "Ships", "--slug", "harbor"], 'There is or was a world "harbor"'),
        (["init", "--title", "Lake", "--theme", "Boats", "--slug", "The Lake"], "only lowercase letters"),
        (["use", "Harbor"], 'There is no world "Harbor". Your worlds: harbor'),
        (["info", "--world", "nowhere"], 'There is no world "nowhere". Your worlds: harbor'),
        (["info", "--world", "Backup Copy"], "only small letters, numbers and hyphens, such as backup-copy"),
        (["info", "--world", "H" * 120], f"such as {'h' * 80}"),
        (["chapter", "--world", "nowhere"], 'There is no world "nowhere"'),
        (["chapter", "--choice", "3"], 'Chapter 1 has no choice "3"'),
        (["chapter", "--choice=-1"], 'Chapter 1 has no choice "-1"'),
        (["chapter", "--choice", "2."], 'Chapter 1 has no choice "2."'),
        (["image", "scene"], "Add --chapter"),
        (["image", "scene", "--chapter", "99", "--prompt", "Orange"], "There is no chapter 99"),
        (["image", "scene", "--chapter", "1"], "Illustrations are turned off. Choose what draws them in Settings"),
    ],
)
def test_mistakes_are_explained_and_change_nothing(harbor, command, reason):
    for name in ("Backup Copy", "H" * 120):
        shutil.copytree(harbor, harbor.parent / name)
    before = (harbor / "world.json").read_bytes()
    with pytest.raises(SystemExit) as stopped:
        main(command)
    assert reason in stopped.value.code
    assert get_current_world() == "harbor"
    assert (harbor / "world.json").read_bytes() == before


@pytest.mark.parametrize(
    "command, reason",
    [
        (["web", "--port", "65536"], "choose a number from 1 to 65535"),
        (["desktop", "--port", "0"], "choose a number from 1 to 65535"),
        (["image", "scene", "--chapter", "1", "--prompt", " "], "it can't be empty"),
    ],
)
def test_options_are_checked_first(command, reason, capsys):
    with pytest.raises(SystemExit):
        main(command)
    assert reason in capsys.readouterr().err


@pytest.mark.parametrize("current", [None, b"", b"\xff"])
def test_worlds_are_listed_when_none_is_chosen(harbor, tmp_path, capsys, current):
    (harbor.parent / "Backup Copy").mkdir()
    (tmp_path / "current").unlink()
    if current is not None:
        (tmp_path / "current").write_bytes(current)
    main(["info"])
    assert capsys.readouterr().out == "Worlds: harbor\n"


def test_a_damaged_world_is_explained(harbor):
    (harbor / "config.json").unlink()
    with pytest.raises(SystemExit, match="This world can't be opened. Its config.json is missing."):
        main(["info"])


def test_titles_are_shown_as_they_are(stored_world, saved_settings, capsys):
    main(["init", "--title", "Sun [/red]", "--theme", "Heat"])
    main(["info"])
    assert "Sun [/red]" in capsys.readouterr().out


def test_a_chapter_waits_for_the_choice_before_it(harbor, writer):
    with pytest.raises(SystemExit) as stopped:
        main(["chapter"])
    assert "  1. Open [it]\n  2. Wait\nAdd --choice" in stopped.value.code
    assert writer == []


@pytest.mark.parametrize("choice, expected", [("2", {"Wait"}), ("Random", {"Open [it]", "Wait"}), ("Run!", {"Run!"})])
def test_a_choice_can_be_a_number_random_or_own_words(harbor, writer, choice, expected):
    main(["chapter", "--choice", choice])
    assert load_world("harbor")[1].chapters[0].chosen.text in expected
    # There is nothing left to choose, so a script can always add this.
    main(["chapter", "--choice", "random"])
    assert [chapter.number for chapter in load_world("harbor")[1].chapters] == [1, 2, 3]


def test_a_chapter_that_could_not_be_saved_is_printed(harbor, monkeypatch, capsys):
    draft = GeneratedChapterDraft(markdown="# The Gate\n\nIt rains.", title="The Gate")
    monkeypatch.setattr("living_storyworld.generator.write_chapter", lambda *args, **options: draft)
    monkeypatch.setattr("living_storyworld.generator.take_notes", lambda *args, **options: ChapterNotes())
    with patch("living_storyworld.generator.write_text", side_effect=OSError(28, "No space left on device")):
        with pytest.raises(SystemExit, match="Chapter 2 could not be saved: No space left on device."):
            main(["chapter", "--choice", "1"])
    assert draft.markdown in capsys.readouterr().out


def test_a_world_is_there_even_if_it_cannot_become_the_current_one(stored_world, saved_settings, capsys):
    with patch("living_storyworld.world.set_current_world", side_effect=PermissionError("in use")):
        main(["init", "--title", "The Pier", "--theme", "Fog"])
    assert load_world("the-pier")[0].title == "The Pier"
    assert "current world" not in capsys.readouterr().out


def test_a_chapter_keeps_the_picture_it_had(harbor, painter):
    save_user_settings(UserSettings(image_provider="comfyui"))
    main(["image", "scene", "--chapter", "1"])
    main(["image", "scene", "--chapter", "1", "--prompt", "The gate at night"])
    chapter = load_world("harbor")[1].chapters[0]
    assert painter == ["A gate", "The gate at night"]
    assert (chapter.scene_filename, chapter.image_model_used) == ("scene-2.png", "model 2")
    assert (chapter.previous_scene, chapter.previous_image_model) == ("scene-1.png", "model 1")


def test_setup_does_not_save_a_key_from_the_environment(saved_settings, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "from-the-environment")
    save_user_settings(UserSettings(gemini_api_key="saved"))
    main(["setup", "--text-provider", "gemini", "--style", "gouache"])
    settings = load_user_settings()
    assert (settings.text_provider, settings.default_style_pack) == ("gemini", "gouache")
    assert settings.default_text_model.startswith("gemini")
    assert settings.gemini_api_key == "saved"
    assert "The Google Gemini key comes from GEMINI_API_KEY" in capsys.readouterr().out


def test_setup_only_asks_for_a_key_that_is_needed(saved_settings, monkeypatch):
    answers = ["", " new key "]
    monkeypatch.setattr("living_storyworld.cli.getpass", lambda question: answers.pop(0))
    main(["setup"])
    main(["setup", "--text-provider", "local", "--text-model", "story-model", "--image-provider", "comfyui"])
    before = json.loads(saved_settings.read_text(encoding="utf-8"))
    assert (before["text_provider"], before["default_text_model"]) == ("local", "story-model")
    with pytest.raises(SystemExit, match="OpenRouter needs an API key. Nothing was changed."):
        main(["setup", "--text-provider", "openrouter"])
    assert json.loads(saved_settings.read_text(encoding="utf-8")) == before
    main(["setup", "--text-provider", "openrouter"])
    assert load_user_settings().openrouter_api_key == "new key"
    answers.append("one key")
    main(["setup", "--text-provider", "openai", "--image-provider", "openai"])
    settings = load_user_settings()
    assert (settings.openai_api_key, settings.text_provider, settings.image_provider) == ("one key", "openai", "openai")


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
    from living_storyworld.presets import PRESETS
    from living_storyworld.providers.text import TextGenerationResult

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


@pytest.mark.parametrize("command", [["chapter"], ["image", "scene", "--prompt", "A boat"]])
def test_cli_leaves_a_world_alone_while_the_app_changes_it(stored_world, monkeypatch, command):
    from living_storyworld.storage import WorldLock

    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: UserSettings())
    with WorldLock("harbor"), pytest.raises(SystemExit, match="Another program is changing this world"):
        main([*command, "--world", "harbor"])


@pytest.mark.parametrize("image_provider", ["none", "comfyui"])
def test_cli_chapter_respects_illustration_settings(stored_world, monkeypatch, image_provider):
    drawn = []

    def write(base, config, state, focus, settings):
        chapter = Chapter(number=1, title="The Clock", filename="chapter-0001.md", image_prompt="A clock")
        state.chapters.append(chapter)
        return chapter

    def draw(base, model, style, prompt, state, settings, number):
        drawn.append((model, prompt))
        return ImageGenerationResult(base / "media" / "scenes" / "scene-0001.png", image_provider, model, None)

    settings = UserSettings(image_provider=image_provider, default_image_model="workflow")
    monkeypatch.setattr("living_storyworld.cli.load_user_settings", lambda: settings)
    monkeypatch.setattr("living_storyworld.cli.generate_chapter", write)
    monkeypatch.setattr("living_storyworld.image.illustrate", draw)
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
    assert opened.get(timeout=5) == "http://127.0.0.1:8001"
