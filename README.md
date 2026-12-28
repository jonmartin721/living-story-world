<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.webp">
    <img src="docs/images/logo-light.webp" alt="Living Storyworld" width="440">
  </picture>
</p>

<p align="center">Write and illustrate stories with AI models on your own computer.</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#local-illustrations">Local illustrations</a> ·
  <a href="#narration">Narration</a> ·
  <a href="docs/how-it-works.md">How it works</a> ·
  <a href="docs/reference.md">Reference</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <a href="https://github.com/jonmartin721/living-story-world/actions"><img src="https://img.shields.io/github/actions/workflow/status/jonmartin721/living-story-world/test.yml?branch=main&label=tests&style=flat-square" alt="Tests"></a>
  <a href="https://codecov.io/gh/jonmartin721/living-story-world"><img src="https://img.shields.io/codecov/c/github/jonmartin721/living-story-world?style=flat-square" alt="Test coverage"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11%2B-2d4d41?style=flat-square" alt="Python 3.11 or newer"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/jonmartin721/living-story-world?style=flat-square&color=2d4d41" alt="MIT license"></a>
</p>

<p align="center">
  <img src="docs/images/banner.webp" alt="One rainy orchard scene cut into slices, each drawn in a different art style">
</p>

Living Storyworld writes an illustrated story one chapter at a time. You decide what happens next, the app remembers what came before, and the characters keep the same faces from one picture to the next. It's built for models you run yourself, so everything you write stays on your own machines.

<p align="center">
  <img src="docs/images/demo.webp" alt="Picking a choice, watching the next chapter being written, and seeing its illustration appear">
  <br>
  <sub>One chapter with its illustration, sped up. It took 48 seconds with Muse Glimmer 1.5 30B on a 32 GB graphics card.</sub>
</p>

https://github.com/user-attachments/assets/f5c724b2-7fde-4249-aff3-cf1baee77312

## What it does

### Characters keep their faces

New characters get a portrait, and later pictures are drawn from it. If you don't like how someone looks, open **People**, change their looks and draw them again.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/people-dark.webp">
  <img src="docs/images/people-light.webp" alt="A chapter with the People panel open. The people in the illustration have the same faces as their portraits.">
</picture>

### The story remembers

Each chapter is written with the latest chapters in full, summaries and passages from older ones, and where every character is now. The app fits as much of that as your model can read, and warns you when it isn't enough.

Small models get some of it wrong. In **People** you can correct what the app noted about a person, a place or a chapter, and turn two entries for the same person into one.

### You choose what happens next

Chapters end with three choices. Click one, or write what happens next in your own words, and the next chapter starts. You can read along while it's written and stop it at any point.

If a chapter goes the wrong way, say what should change and have it rewritten. Every version is kept, so you can go back to an earlier one.

### Listen to a chapter

Click **Listen** to have a chapter read aloud by a voice model on your computer. The page follows along and marks the sentence being read. You can skip by paragraph and change the voice or the speed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/listen-dark.webp">
  <img src="docs/images/listen-light.webp" alt="A chapter being read aloud, with the current sentence marked and the player at the bottom">
</picture>

### Export a book

Save a world as an EPUB for e-readers, or as a single web page you can send to someone, print or save as a PDF. Both include your illustrations, and the app makes a cover from the one you choose.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/export-dark.webp">
    <img src="docs/images/export-light.webp" alt="The Export window with the finished cover and the options for format and cover picture" width="640">
  </picture>
</p>

### Twelve art styles

<table>
  <tr>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/storybook-ink.webp" alt="The same scene in the Storybook ink style"><br><sub>Storybook ink</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/watercolor-dream.webp" alt="The same scene in the Watercolor dream style"><br><sub>Watercolor dream</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/gouache.webp" alt="The same scene in the Gouache style"><br><sub>Gouache</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/oil-painting.webp" alt="The same scene in the Oil painting style"><br><sub>Oil painting</sub></td>
  </tr>
  <tr>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/art-nouveau.webp" alt="The same scene in the Art nouveau style"><br><sub>Art nouveau</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/linocut.webp" alt="The same scene in the Linocut style"><br><sub>Linocut</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/comic-book.webp" alt="The same scene in the Comic book style"><br><sub>Comic book</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/noir-sketch.webp" alt="The same scene in the Noir sketch style"><br><sub>Noir sketch</sub></td>
  </tr>
  <tr>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/anime.webp" alt="The same scene in the Anime style"><br><sub>Anime</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/cinematic.webp" alt="The same scene in the Cinematic style"><br><sub>Cinematic</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/pixel-rpg.webp" alt="The same scene in the Pixel RPG style"><br><sub>Pixel RPG</sub></td>
    <td align="center" width="25%"><img src="frontend/src/features/worlds/styles/lowpoly-iso.webp" alt="The same scene in the Low-poly isometric style"><br><sub>Low-poly isometric</sub></td>
  </tr>
</table>

There are also 12 story types, from cozy adventure to cosmic horror.

### Your library

Every world has its own characters, art style and story type, and takes its colors from its own pictures. Open one and you're back where you stopped reading. **Ctrl+K** finds chapters, people, places and passages in all of them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/library-dark.webp">
  <img src="docs/images/library-light.webp" alt="The library with six illustrated worlds">
</picture>

## Works with

|  | On your computer | Hosted, optional |
| --- | --- | --- |
| **Writing** | Ollama, LM Studio, llama.cpp, vLLM, KoboldCpp or any other OpenAI-compatible server | OpenAI, Gemini, OpenRouter |
| **Illustrations** | ComfyUI, with FLUX.2 klein built in or your own workflow | AI Horde, OpenAI |
| **Narration** | Kokoro or another OpenAI-compatible speech server | |

The app never switches to a hosted service by itself. If you choose one, your story is sent to that company.

## Quick start

You can look around first. Skip to step 2 and click **Read a sample** for a story with four illustrated chapters. You can write the fifth once you have a model.

**1. Start a model server.** If you don't have one, install [Ollama](https://ollama.com/download) and download a model that fits your graphics card. The model matters more for the writing than anything else here. With 24 GB of video memory, try [Muse Glimmer 1.5](https://ollama.com/library/muse-glimmer-1.5:30b), which wrote the best chapters in testing and has an Apache 2.0 license:

```bash
ollama pull muse-glimmer-1.5
```

**2. Start the app.** Download it for [Windows](https://github.com/jonmartin721/living-story-world/releases/latest/download/LivingStoryworld-windows-x64.exe), [macOS](https://github.com/jonmartin721/living-story-world/releases/latest/download/LivingStoryworld-macos-arm64) (Apple silicon) or [Linux](https://github.com/jonmartin721/living-story-world/releases/latest/download/LivingStoryworld-linux-x64), and put it in a folder of its own. Your worlds are saved next to it.

<details>
<summary>If your computer blocks it</summary>

The downloads aren't signed. On Windows, click **More info**, then **Run anyway**. On macOS and Linux, open a terminal in the folder and allow the file to run:

```bash
# macOS
xattr -d com.apple.quarantine LivingStoryworld-macos-arm64
chmod +x LivingStoryworld-macos-arm64
./LivingStoryworld-macos-arm64

# Linux
chmod +x LivingStoryworld-linux-x64
./LivingStoryworld-linux-x64
```

</details>

<details>
<summary>Run it from source instead</summary>

You need [Git](https://git-scm.com/downloads) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone https://github.com/jonmartin721/living-story-world.git
cd living-story-world
uv run --python 3.12 --no-project --with-requirements requirements.txt python -m living_storyworld
```

Without uv, install [Python 3.11 or newer](https://www.python.org/downloads/), then run this in the `living-story-world` folder.

Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m living_storyworld
```

macOS and Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m living_storyworld
```

The app then opens in your browser at `http://127.0.0.1:8001`.

</details>

**3. Check your model.** The app picks a model server that's running on your computer, or waits until you start one. To use another server or model, open **Settings**. For Muse Glimmer, set **Reasoning** to **Low** there, or it takes about four times as long.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/settings-dark.webp">
    <img src="docs/images/settings-light.webp" alt="Settings showing a llama.cpp server that was found on this computer" width="480">
  </picture>
</p>

**4. Create a world.** Give it a title and a premise, or start from **Random idea**.

If your server isn't listed, it uses an unusual port or is on another computer. Choose **Local OpenAI-compatible server** and enter its address, such as `http://192.168.1.20:1234/v1`.

## Local illustrations

Use **ComfyUI** with **FLUX.2 klein 4B**, which has an Apache 2.0 license and uses about 13 GB of video memory. Put these three files in ComfyUI's `models` folder:

| File | Folder |
| --- | --- |
| [flux-2-klein-4b.safetensors](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B/resolve/main/flux-2-klein-4b.safetensors) (7.8 GB) | `diffusion_models` |
| [qwen_3_4b_fp4_flux2.safetensors](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/text_encoders/qwen_3_4b_fp4_flux2.safetensors) (3.8 GB) | `text_encoders` |
| [flux2-vae.safetensors](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/vae/flux2-vae.safetensors) (0.3 GB) | `vae` |

Start ComfyUI and click **Use** next to it in Settings. Each new character in an illustrated chapter gets a portrait, and later scenes are drawn from it, so their face stays the same. A scene can use up to four portraits, and anyone else in it follows their written looks. The portraits are in the **People** panel, where you can change someone's looks and draw them again.

To use another model, import a workflow in **API format** and select its positive prompt node. Characters then follow their written looks only. [More about workflows](docs/reference.md#comfyui-workflows)

## Narration

Use [Kokoro](https://github.com/remsky/Kokoro-FastAPI), a small voice model with an Apache 2.0 license. It doesn't need a graphics card. With [Docker](https://docs.docker.com/get-started/get-docker/) installed, this starts it and takes about 5 GB of disk space:

```bash
docker run -d --name kokoro -p 127.0.0.1:8880:8880 ghcr.io/remsky/kokoro-fastapi-cpu:v0.11.0
```

After a restart, start it again with `docker start kokoro`. The app looks for it at that address, so there's nothing to set up. Click **Listen** at the top of a chapter, and it starts after a few seconds. What was read is saved, so the next time it starts right away. [More about speech servers](docs/reference.md#speech-servers)

## How a chapter is made

```mermaid
flowchart TB
    choice([Your choice]) --> plan[Plan the chapter]
    memory[(Story so far)] --> plan
    plan --> write[Write the chapter]
    write --> notes[Take notes]
    notes --> memory
    notes --> portraits[Draw new characters]
    portraits --> picture[Draw the scene]
```

A chapter usually takes three requests to the model. The first one makes a short plan. The second one writes plain prose, so you can read along. The third one reads the finished chapter and notes down what happened, who was there and what they look like. The chapter is saved before anything is drawn, so a failed picture never costs you the text. [Read more](docs/how-it-works.md)

**Built with** Python, FastAPI, React and TypeScript.

## Why I built this

Most AI story generators are goldfish: write one scene, forget everything, write another. I wanted to see if we could maintain a persistent narrative universe where characters, locations and plot threads survive across generations instead of getting amnesia every chapter.

The first version could only use hosted services. Local models have gotten a lot better since then, and that's what got me working on this again. The new version is built for running them yourself, so what you make with it stays private.

## Contributing

Bug reports and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the setup and code style, and bugs go in [issues](https://github.com/jonmartin721/living-story-world/issues).

## License

[MIT](LICENSE). The interface includes open-source packages and fonts, and their licenses are in [licenses.md](living_storyworld/web/licenses.md). The downloads also list the ones of their Python packages, at the bottom of Settings.
