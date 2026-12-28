"""Character portraits: when they are drawn, how scenes use them and what happens to old ones."""

import asyncio
import json
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import pytest
import requests

from living_storyworld.api.chapters import ChapterGenerateRequest, ChapterRewriteRequest
from living_storyworld.chapter_jobs import StopSignal, run_chapter_job
from living_storyworld.config import SCENE_FRAMING, STYLE_PACKS
from living_storyworld.exceptions import LivingStoryworldError, describe_error
from living_storyworld.generator import GeneratedChapterDraft
from living_storyworld.image import MAX_REFERENCES, delete_unused_pictures, draw_portrait, illustrate
from living_storyworld.models import Chapter, ChapterNotes, ChapterVersion, Character, WorldState
from living_storyworld.providers.image import ImageGenerationResult
from living_storyworld.providers.local_image import KLEIN, ComfyUIProvider, find_klein
from living_storyworld.settings import UserSettings
from living_storyworld.webapp import app
from living_storyworld.world import load_world, save_world
from tests.conftest import LoadedPage

FILES = {
    "diffusion_models": ["flux-2-klein-base-4b.safetensors", "flux/flux-2-klein-4b-fp8.safetensors"],
    "text_encoders": ["clip_l.safetensors", "qwen_3_4b_fp4_flux2.safetensors"],
    "vae": ["ae.safetensors", "flux2-vae.safetensors"],
}


def people(*names, **details):
    return {
        name.lower(): Character(id=name.lower(), name=name, looks=f"a tall person with a {name} badge", last_seen=1, **details)
        for name in names
    }


@pytest.fixture
def service(monkeypatch):
    """An illustration service that can copy people from pictures. requests has what it was asked."""
    provider = MagicMock(takes_references=True, requests=[])

    def generate(**request):
        provider.requests.append(request)
        request["output_path"].write_bytes(b"image")
        return ImageGenerationResult(request["output_path"], "comfyui", KLEIN, None)

    provider.generate.side_effect = generate
    settings = UserSettings(image_provider="comfyui")
    monkeypatch.setattr("living_storyworld.image.get_image_provider", lambda *args, **options: provider)
    for module in ("api.characters", "api.images"):
        monkeypatch.setattr(f"living_storyworld.{module}.load_user_settings", lambda: settings)
    provider.settings = settings
    return provider


def fail_at_the_scene(service):
    draw = service.generate.side_effect

    def generate(**request):
        if request["references"]:
            raise RuntimeError("Out of memory")
        return draw(**request)

    service.generate.side_effect = generate


class TestIllustrate:
    def test_new_people_get_a_portrait_that_the_scene_uses(self, tmp_path, service):
        state = WorldState(characters=people("Bryn", "Olin"))
        drawing = []
        illustrate(tmp_path, "workflow", "comic-book", "Olin waves at Bryn.", state, service.settings, 1, on_portrait=drawing.append)

        bryn, olin, scene = service.requests
        assert drawing == ["Bryn", "Olin", None]
        assert (bryn["aspect_ratio"], scene["aspect_ratio"]) == ("3:4", "16:9")
        assert bryn["prompt"].startswith(f"{STYLE_PACKS['comic-book']} Close-up portrait")
        assert "a tall person with a Bryn badge" in bryn["prompt"]
        assert SCENE_FRAMING["comic-book"] in scene["prompt"] and SCENE_FRAMING["comic-book"] not in bryn["prompt"]
        assert scene["prompt"].endswith(
            "Olin (the person in image 1, a tall person with a Olin badge) waves at "
            "Bryn (the person in image 2, a tall person with a Bryn badge)."
        )
        portraits = [tmp_path / "media/portraits" / state.characters[name].portrait for name in ("olin", "bryn")]
        assert scene["references"] == portraits and all(path.exists() for path in portraits)

        service.requests.clear()
        illustrate(tmp_path, "workflow", "comic-book", "Bryn sleeps.", state, service.settings, 2)
        assert [request["references"] for request in service.requests] == [portraits[1:]]

    def test_only_people_in_the_chapter_or_the_scene_are_drawn(self, tmp_path, service):
        state = WorldState(characters=people("Bryn", "Olin", "Tove"))
        state.characters["bryn"].last_seen = state.characters["olin"].last_seen = 4
        state.characters["tove"].looks = None
        illustrate(tmp_path, "workflow", "gouache", "Bryn sleeps.", state, service.settings, 5)
        assert [bool(person.portrait) for person in state.characters.values()] == [True, False, False]

    def test_other_services_get_the_looks_alone(self, tmp_path, service):
        service.takes_references = False
        state = WorldState(characters=people("Bryn"))
        illustrate(tmp_path, "workflow", "gouache", "Bryn sleeps.", state, service.settings, 1)
        (scene,) = service.requests
        assert scene["prompt"].endswith("Bryn (a tall person with a Bryn badge) sleeps.")
        assert not scene["references"] and state.characters["bryn"].portrait is None

    def test_a_crowd_stays_within_what_the_model_takes(self, tmp_path, service):
        names = ["Ada", "Bryn", "Cole", "Dora", "Egil"]
        state = WorldState(characters=people(*names))
        illustrate(tmp_path, "workflow", "gouache", " and ".join(names) + " sing.", state, service.settings, 1)
        scene = service.requests[-1]
        assert len(scene["references"]) == MAX_REFERENCES == 4
        assert "Egil (a tall person with a Egil badge)" in scene["prompt"]

    def test_a_portrait_missing_from_the_disk_is_left_out(self, tmp_path, service):
        state = WorldState(characters=people("Bryn", portrait="gone.png"))
        illustrate(tmp_path, "workflow", "gouache", "Bryn sleeps.", state, service.settings, 1)
        assert not service.requests[-1]["references"] and "image 1" not in service.requests[-1]["prompt"]


@pytest.mark.parametrize(
    "looks, drawn",
    [
        (
            "a boy of thirteen with light brown hair, wearing a faded blue shirt, dark trousers, and canvas shoes",
            "a boy of thirteen with light brown hair, wearing a faded blue shirt",
        ),
        (
            "a tall man with a lined face, and worn brown work trousers and a dark green jacket",
            "a tall man with a lined face, a dark green jacket",
        ),
        ("a man in his forties in dark trousers", "a man in his forties"),
        ("a woman with a scar, dark trousers with a pen in the pocket", "a woman with a scar"),
        ("Boots, skirt", "Boots, skirt"),
        ("salt and pepper beard, and a wool cap", "salt and pepper beard, and a wool cap"),
        ("boot-black hair, a long blue coat over muddy boots", "boot-black hair, a long blue coat"),
        ("a red scarf, a white shirt tucked into a skirt and a straw hat", "a red scarf, a white shirt, a straw hat"),
        ("brown boots and a red scarf", "a red scarf"),
    ],
)
def test_portraits_leave_out_clothes_below_the_waist(tmp_path, service, looks, drawn):
    bryn = Character(id="bryn", name="Bryn", looks=looks)
    draw_portrait(tmp_path, "workflow", "gouache", bryn, service.settings)
    assert f"filling the frame. {drawn}, facing the viewer." in service.requests[0]["prompt"]
    assert bryn.looks == looks


def test_only_the_last_two_portraits_stay_on_disk(tmp_path, service):
    state = WorldState(characters=people("Bryn"))
    bryn = state.characters["bryn"]
    small = tmp_path / "media/small"
    small.mkdir(parents=True)
    drawn = []
    for _ in range(3):
        draw_portrait(tmp_path, "workflow", "gouache", bryn, service.settings)
        drawn.append(bryn.portrait)
        (small / bryn.portrait.replace(".png", ".jpg")).write_bytes(b"small")
    delete_unused_pictures(tmp_path, state)
    assert [bryn.previous_portrait, bryn.portrait] == drawn[1:]
    assert {path.name for path in (tmp_path / "media/portraits").iterdir()} == set(drawn[1:])
    assert {path.stem for path in small.iterdir()} == {name.removesuffix(".png") for name in drawn[1:]}


class TestChapters:
    async def write(self, slug, notes, *, stop=None, **options):
        draft = GeneratedChapterDraft(markdown="# New\nNew story", title="New")
        queue = asyncio.Queue()
        with (
            patch("living_storyworld.chapter_jobs.write_chapter", return_value=draft),
            patch("living_storyworld.chapter_jobs.take_notes", return_value=notes),
        ):
            request = ChapterRewriteRequest() if options else ChapterGenerateRequest()
            settings = UserSettings(image_provider="comfyui")
            await run_chapter_job(slug, request, queue, "job", None, settings=settings, stop=stop, **options)
        return [queue.get_nowait() for _ in range(queue.qsize())]

    @staticmethod
    def notes(*names):
        described = [{"name": name, "description": "", "looks": f"a person with a {name} badge", "status": ""} for name in names]
        return ChapterNotes(summary="Summary", image_prompt=" and ".join(names) + " wait.", characters=described)

    @pytest.mark.asyncio
    async def test_progress_says_who_is_being_drawn(self, stored_world, service):
        cfg, _, base = stored_world
        updates = await self.write(cfg.slug, self.notes("Bryn"))
        assert any(update.get("message", "").startswith("Drawing Bryn...") for update in updates)
        portrait = load_world(cfg.slug)[1].characters["bryn"].portrait
        assert (base / "media/portraits" / portrait).exists()

    @pytest.mark.asyncio
    async def test_a_stop_keeps_the_portraits_already_drawn(self, stored_world, service):
        cfg, _, _ = stored_world
        stop, draw = StopSignal(), service.generate.side_effect

        def stop_at_the_second(**request):
            if service.requests:
                stop.set()
            return draw(**request)

        service.generate.side_effect = stop_at_the_second
        updates = await self.write(cfg.slug, self.notes("Bryn", "Olin"), stop=stop)
        assert updates[-1]["stage"] == "complete"
        characters = load_world(cfg.slug)[1].characters
        assert characters["bryn"].portrait and not characters["olin"].portrait

    @pytest.mark.asyncio
    async def test_a_failed_scene_keeps_the_portraits_already_drawn(self, stored_world, service):
        cfg, _, base = stored_world
        fail_at_the_scene(service)
        updates = await self.write(cfg.slug, self.notes("Bryn"))
        assert "Out of memory" in updates[-1]["chapter"]["warning"]
        assert (base / "media/portraits" / load_world(cfg.slug)[1].characters["bryn"].portrait).exists()

    @pytest.mark.asyncio
    async def test_rewriting_the_first_chapter_keeps_looks_changed_since(self, stored_world, service):
        cfg, _, base = stored_world
        await self.write(cfg.slug, self.notes("Bryn"))
        _, state, dirs = load_world(cfg.slug)
        bryn = state.characters["bryn"]
        bryn.looks = "a short person"
        draw_portrait(base, "workflow", "gouache", bryn, service.settings)
        save_world(cfg.slug, cfg, state, dirs)

        await self.write(cfg.slug, self.notes("Bryn", "Olin"), chapter_num=1)
        characters = load_world(cfg.slug)[1].characters
        assert (characters["bryn"].looks, characters["bryn"].portrait) == ("a short person", bryn.portrait)
        assert characters["olin"].looks == "a person with a Olin badge"
        assert sorted(path.name for path in (base / "media/portraits").iterdir()) == sorted(
            [bryn.previous_portrait, *(person.portrait for person in characters.values())]
        )

    @pytest.mark.asyncio
    async def test_portraits_stay_for_the_people_of_every_version(self, stored_world, service, monkeypatch):
        cfg, _, base = stored_world
        monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
        await self.write(cfg.slug, self.notes("Bryn"))
        await self.write(cfg.slug, self.notes("Bryn", "Olin"))
        client = LoadedPage(app)
        redrawn = client.post(f"/api/worlds/{cfg.slug}/portraits/bryn", json={"looks": "a short person"}).json()

        def on_disk():
            return sorted(path.name for path in (base / "media/portraits").iterdir())

        olin = load_world(cfg.slug)[1].characters["olin"].portrait
        await self.write(cfg.slug, self.notes("Bryn", "Tove"), chapter_num=2)
        characters = load_world(cfg.slug)[1].characters
        assert set(characters) == {"bryn", "tove"}
        assert (characters["bryn"].looks, characters["bryn"].portrait) == ("a short person", redrawn["portrait"])
        assert on_disk() == sorted([olin, redrawn["previous_portrait"], *(person.portrait for person in characters.values())])

        assert client.delete(f"/api/worlds/{cfg.slug}/chapters/2").status_code == 200
        assert load_world(cfg.slug)[1].characters["bryn"].portrait == redrawn["portrait"]
        assert on_disk() == sorted([redrawn["previous_portrait"], redrawn["portrait"]])


def test_portraits_that_only_another_version_shows_stay_on_disk(tmp_path):
    folder = tmp_path / "media/portraits"
    folder.mkdir(parents=True)
    for name in ("first.png", "third.png", "nobody.png", "corrected.png"):
        (folder / name).write_bytes(b"image")
    chapter = Chapter(number=1, title="One", filename="3.md", version=3)
    for number, everyone in ((1, people("Bryn", portrait="first.png")), (2, {})):
        old = Chapter(number=1, title="One", filename=f"{number}.md", version=number)
        chapter.other_versions.append(ChapterVersion(old, WorldState(characters=everyone).entities()))
    state = WorldState(characters=people("Bryn", portrait="third.png"), chapters=[chapter])
    # Someone gets their latest portrait back with the version they are in.
    state.absent_characters = people("Olin", portrait="corrected.png")
    delete_unused_pictures(tmp_path, state)
    assert sorted(path.name for path in folder.iterdir()) == ["corrected.png", "first.png", "third.png"]


class TestPortraitApi:
    @pytest.fixture
    def draw(self, stored_world, service, monkeypatch):
        cfg, state, base = stored_world
        monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
        state.characters = {**people("Bryn"), "tove": Character(id="tove", name="Tove")}
        state.chapters = [Chapter(number=1, title="One", filename="1.md")]
        save_world(cfg.slug, cfg, state)
        address = f"/api/worlds/{cfg.slug}/portraits"
        return lambda person, **body: LoadedPage(app).post(f"{address}/{quote(person, safe='')}", json=body)

    def test_draws_from_the_saved_or_the_new_looks(self, draw, service):
        first = draw("bryn").json()
        assert first["corrected"] == []
        second = draw("bryn", looks=" a short\nperson ").json()
        assert second["corrected"] == ["looks"]
        assert first["looks"] == "a tall person with a Bryn badge" and second["looks"] == "a short person"
        assert "a short person" in service.requests[-1]["prompt"]
        assert load_world("harbor")[1].characters["bryn"].portrait == second["portrait"]

    def test_the_reader_can_go_back_to_the_portrait_before(self, draw, service):
        first, second = draw("bryn").json()["portrait"], draw("bryn").json()["portrait"]
        previous = "/api/worlds/harbor/portraits/bryn"
        assert LoadedPage(app).put(previous).json()["portrait"] == first
        assert LoadedPage(app).put(previous).json()["portrait"] == second
        assert LoadedPage(app).put(previous.replace("bryn", "tove")).status_code == 404

    def test_the_looks_go_back_with_the_portrait(self, draw, service):
        draw("bryn")
        draw("bryn", looks="a short person")
        previous = "/api/worlds/harbor/portraits/bryn"
        for looks in ("a tall person with a Bryn badge", "a short person"):
            shown = LoadedPage(app).put(previous).json()
            assert (shown["looks"], shown["corrected"]) == (looks, ["looks"])
        # A portrait redrawn from the same looks
        draw("bryn")
        assert LoadedPage(app).put(previous).json()["looks"] == "a short person"

    def test_corrected_looks_are_not_mixed_up_with_an_older_portrait(self, draw, service):
        def scene():
            assert LoadedPage(app).post("/api/worlds/harbor/images", json={"prompt": "Bryn sleeps."}).status_code == 200
            return len(service.requests[-1]["references"]), "a short person" in service.requests[-1]["prompt"]

        first = draw("bryn").json()
        assert scene() == (1, False)
        world = "/api/worlds/harbor"
        assert LoadedPage(app).put(f"{world}/characters/bryn", json={"looks": "a short person"}).status_code == 204
        assert scene() == (0, True)
        draw("bryn")
        assert scene()[0] == 1
        # Each portrait keeps the looks it was drawn from.
        LoadedPage(app).put(f"{world}/characters/bryn", json={"looks": "an old person"})
        for looks in (first["looks"], "a short person"):
            shown = LoadedPage(app).put(f"{world}/portraits/bryn").json()
            assert shown["looks"] == shown["drawn_from"] == looks

    def test_older_portraits_are_not_used_with_corrected_looks(self, draw, service, stored_world):
        """Up to 3.1 they did not say what they were drawn from."""
        cfg, state, base = stored_world
        draw("bryn")
        state = load_world(cfg.slug)[1]
        state.characters["bryn"].drawn_from = None
        save_world(cfg.slug, cfg, state)
        for looks, references in ((None, 1), ("a short person", 0)):
            if looks:
                LoadedPage(app).put("/api/worlds/harbor/characters/bryn", json={"looks": looks})
            LoadedPage(app).post("/api/worlds/harbor/images", json={"prompt": "Bryn sleeps."})
            assert len(service.requests[-1]["references"]) == references

    def test_looks_from_an_old_page_do_not_replace_a_correction(self, draw, service):
        old = {"looks": "a tall person with a Bryn badge", "portrait": None}
        LoadedPage(app).put("/api/worlds/harbor/characters/bryn", json={"looks": "a short person"})
        assert draw("bryn", looks="a tall person with a hat", shown=old).status_code == 409
        assert load_world("harbor")[1].characters["bryn"].looks == "a short person" and not service.requests

    def test_says_what_is_missing(self, draw, service):
        assert draw("nobody").status_code == 404
        assert draw("tove").json()["detail"] == "Describe what they look like first."
        service.settings.image_provider = "none"
        assert "service for pictures" in draw("bryn").json()["detail"]

    @pytest.mark.parametrize("person", ["npc:mara", "../../mara", "mara/vell", "mara#1", 'the "mara"?'])
    def test_ids_from_older_worlds_can_be_anything(self, draw, service, stored_world, person):
        cfg, state, base = stored_world
        state.characters[person] = Character(id=person, name="Mara", looks="a tall person")
        save_world(cfg.slug, cfg, state)
        assert draw(person).json()["portrait"] == load_world(cfg.slug)[1].characters[person].portrait
        assert len(list((base / "media/portraits").glob("*.png"))) == 1

    @pytest.mark.parametrize("works", [True, False])
    def test_a_picture_without_a_chapter_keeps_the_new_portrait(self, draw, service, works):
        if not works:
            fail_at_the_scene(service)
        response = LoadedPage(app).post("/api/worlds/harbor/images", json={"prompt": "Bryn sleeps."})
        assert response.status_code == (200 if works else 502)
        assert load_world("harbor")[1].characters["bryn"].portrait

    def test_a_failure_changes_nothing(self, draw, service):
        service.generate.side_effect = LivingStoryworldError("ComfyUI is not answering")
        response = draw("bryn", looks="a short person")
        assert response.status_code == 502 and "not answering" in response.json()["detail"]
        assert load_world("harbor")[1].characters["bryn"].looks == "a tall person with a Bryn badge"


class TestOtherPages:
    """Another page can have changed the picture or Settings since this one was loaded."""

    @pytest.fixture(params=["image", "portrait"])
    def kind(self, request, stored_world, service, monkeypatch):
        cfg, state, base = stored_world
        monkeypatch.setattr("living_storyworld.api.dependencies.WORLDS_DIR", base.parent)
        state.characters = people("Bryn")
        state.chapters = [Chapter(number=1, title="One", filename="1.md", image_prompt="The pier.")]
        save_world(cfg.slug, cfg, state)
        return request.param

    @pytest.fixture
    def draw(self, kind):
        image = kind == "image"
        address = f"/api/worlds/harbor/{'images' if image else 'portraits/bryn'}"
        body = {"chapter": 1} if image else {}
        return lambda params=None, **more: LoadedPage(app).post(address, params=params, json={**body, **more})

    @pytest.fixture
    def go_back(self, kind):
        address = f"/api/worlds/harbor/{'images/1/previous' if kind == 'image' else 'portraits/bryn'}"
        return lambda params=None, **body: LoadedPage(app).put(address, params=params, json=body)

    @staticmethod
    def shown(kind):
        """What a page that is loaded now would say."""
        page = LoadedPage(app).get("/api/worlds/harbor").json()
        if kind == "image":
            return page["chapters"][0]["scene"] or ""
        person = page["state"]["characters"]["bryn"]
        return {field: person.get(field) for field in ("looks", "portrait")}

    def test_a_picture_from_another_page_is_not_replaced(self, kind, draw, go_back, service):
        nothing = self.shown(kind)
        assert draw(shown=nothing).status_code == 200
        first = self.shown(kind)
        assert draw(shown=first).status_code == 200
        second, asked = self.shown(kind), len(service.requests)
        for change in (draw, go_back):
            for old in (nothing, first):
                refused = change(shown=old)
                assert refused.status_code == 409 and "somewhere else" in refused.json()["detail"]
        assert (self.shown(kind), len(service.requests)) == (second, asked)
        assert go_back(shown=second).status_code == 200
        assert self.shown(kind) == first

    def test_an_old_page_changes_nothing(self, kind, draw, go_back, service):
        assert draw().status_code == draw().status_code == 200
        now, asked = self.shown(kind), len(service.requests)
        for change in (draw, go_back):
            for params, reason in (({"latest": "another.md"}, "has changed"), ({}, "older version of the app")):
                refused = change(params)
                assert refused.status_code == 409 and reason in refused.json()["detail"]
        assert (self.shown(kind), len(service.requests)) == (now, asked)

    def test_nothing_goes_to_a_service_the_page_does_not_know(self, draw, service):
        here = {"image_provider": "comfyui", "image_address": service.settings.comfyui_base_url}
        assert draw(services=here).status_code == 200
        service.requests.clear()
        service.settings.comfyui_base_url = "http://attic:8188"
        for provider, address in (("comfyui", "http://attic:8188"), ("openai", "")):
            service.settings.image_provider = provider
            refused = draw(services=here)
            assert refused.status_code == 409 and not service.requests
            assert refused.json()["detail"] == {
                "error": "Settings changed since this page was opened.",
                "services": {"image_provider": provider, "image_address": address},
            }
            assert draw(services=refused.json()["detail"]["services"]).status_code == 200
            service.requests.clear()


class TestKlein:
    """Drawing without a workflow of the user's own."""

    @pytest.fixture
    def comfyui(self, monkeypatch):
        files, sent = {folder: list(names) for folder, names in FILES.items()}, []

        def reply(data, status=200):
            return MagicMock(status_code=status, json=lambda: data)

        def get(url, **options):
            folder = url.rsplit("/", 1)[-1]
            return reply(files[folder]) if folder in files else reply({}, 404)

        def post(url, files=None, **options):
            sent.append(files["image"][0])
            return reply({"name": f"stored-{files['image'][0]}"})

        monkeypatch.setattr("living_storyworld.settings.load_user_settings", lambda: UserSettings())
        monkeypatch.setattr("living_storyworld.providers.local_image.requests.get", get)
        monkeypatch.setattr("living_storyworld.providers.local_image.requests.post", post)
        run = MagicMock()
        monkeypatch.setattr(ComfyUIProvider, "_run", lambda self, workflow, path: run(workflow))
        return MagicMock(files=files, sent=sent, run=run)

    def test_builds_the_workflow_from_the_installed_files(self, comfyui, tmp_path):
        portraits = [tmp_path / "bryn.png", tmp_path / "olin.png"]
        for path in portraits:
            path.write_bytes(b"image")
        provider = ComfyUIProvider()
        assert provider.takes_references
        result = provider.generate("Bryn waves", tmp_path / "scene.png", "3:4", references=portraits)

        workflow = comfyui.run.call_args.args[0]
        assert result.model == KLEIN
        assert workflow["model"]["inputs"]["unet_name"] == "flux/flux-2-klein-4b-fp8.safetensors"
        assert workflow["prompt"]["inputs"]["text"] == "Bryn waves"
        assert (workflow["canvas"]["inputs"]["width"], workflow["canvas"]["inputs"]["height"]) == (768, 1024)
        assert workflow["image 2"]["inputs"]["image"] == "stored-living-storyworld-olin.png"
        # Both sides of the guidance go through every portrait.
        for kind, side in (("prompt", "positive"), ("nothing", "negative")):
            assert workflow["guide"]["inputs"][side] == [f"{kind} 2", 0]
            assert workflow[f"{kind} 2"]["inputs"]["conditioning"] == [f"{kind} 1", 0]
            assert workflow[f"{kind} 1"]["inputs"]["conditioning"] == [kind, 0]
        # Every link leads to a node.
        links = [value[0] for node in workflow.values() for value in node["inputs"].values() if isinstance(value, list)]
        assert set(links) <= set(workflow)
        json.dumps(workflow)

    def test_finds_the_files_in_any_folder_and_prefers_the_recommended_ones(self, comfyui):
        comfyui.files.update(
            diffusion_models=[
                "flux-2-klein-4b-base/model.safetensors",
                "flux-2-klein-4b/flux-2-klein-base-4b.safetensors",
                "base-models\\flux-2-klein-4b-fp8.safetensors",
                "base-models\\flux-2-klein-4b.safetensors",
            ],
            text_encoders=["base-models/qwen_3_4b_fp4_flux2.safetensors"],
            vae=["base-models/flux2-vae.safetensors"],
        )
        assert list(find_klein("http://127.0.0.1:8188").values()) == [
            "base-models\\flux-2-klein-4b.safetensors",
            "base-models/qwen_3_4b_fp4_flux2.safetensors",
            "base-models/flux2-vae.safetensors",
        ]

    def test_names_the_files_to_add(self, comfyui, tmp_path):
        comfyui.files.update(diffusion_models=["flux-2-klein-base-4b.safetensors"], vae=[])
        with pytest.raises(LivingStoryworldError) as caught:
            ComfyUIProvider().generate("Harbor", tmp_path / "scene.png")
        message = describe_error(caught.value, "")
        assert "flux-2-klein-4b.safetensors, flux2-vae.safetensors" in message and "qwen" not in message
        comfyui.run.assert_not_called()

    def test_the_connection_check_lists_missing_files(self, comfyui, monkeypatch):
        monkeypatch.setattr("living_storyworld.api.settings.is_comfyui", lambda url, timeout: True)
        body = {"provider": "comfyui", "base_url": "http://127.0.0.1:8188"}
        check = lambda: LoadedPage(app).post("/api/settings/comfyui", json=body)  # noqa: E731
        assert check().json()["missing"] == []
        comfyui.files["vae"].clear()
        assert check().json()["missing"] == ["flux2-vae.safetensors"]
        del comfyui.files["vae"]
        assert check().json()["missing"] == ["flux2-vae.safetensors"]
        monkeypatch.setattr(
            "living_storyworld.providers.local_image.requests.get", MagicMock(side_effect=requests.ConnectionError)
        )
        assert check().status_code == 400
