# Living Storyworld

[![Release](https://img.shields.io/github/v/release/jonmartin721/living-story-world?style=flat-square)](https://github.com/jonmartin721/living-story-world/releases)
[![Tests](https://img.shields.io/github/actions/workflow/status/jonmartin721/living-story-world/test.yml?branch=main&label=tests&style=flat-square)](https://github.com/jonmartin721/living-story-world/actions)
[![codecov](https://codecov.io/gh/jonmartin721/living-story-world/branch/main/graph/badge.svg)](https://codecov.io/gh/jonmartin721/living-story-world)
[![Python](https://img.shields.io/badge/dynamic/toml?url=https://raw.githubusercontent.com/jonmartin721/living-story-world/main/pyproject.toml&query=project.requires-python&label=python&style=flat-square&color=blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/jonmartin721/living-story-world?style=flat-square)](LICENSE)
[![Code style](https://img.shields.io/badge/code%20style-ruff-black?style=flat-square)](https://github.com/astral-sh/ruff)

>NovelAI but chill

![An illustrated chapter in the reader](screenshots/reading-mode.jpg)

An AI storytelling engine that writes illustrated chapters while maintaining memory. Characters remember past events, locations build history, and your choices actually matter going forward.

**It runs on local models first.** The app finds the model servers already running on your computer, fits the story to your model's context size, and can draw each character with the same face in every picture. There is no account to create and no API key to buy. With local models, your stories and pictures stay on your own machines. Hosted services are optional.

I built this to explore whether AI could handle long-form narrative without turning into word salad by Chapter 3. The interesting engineering problems: keeping a knowledge graph consistent across generations, orchestrating multiple AI providers (text + image) with clean abstractions, and streaming progress in real-time without blocking the UI.

**Built with:** Python, FastAPI, Server-Sent Events, NovelAI-style memory system

---

## Why I Built This

Most AI story generators are goldfish—write one scene, forget everything, write another. I wanted to see if we could maintain a persistent narrative universe where entities (characters, locations, plot threads) survive across generations instead of getting amnesia every chapter.

The project started as an experiment in combining modern AI models with classic text adventure mechanics. Could we have the narrative depth of a novel without requiring the creative effort that services like NovelAI demand from users?

The first version could only use hosted services. Local models have gotten a lot better since then, and that's what got me working on this again. The new version is built for running them yourself, so what you make with it stays private.

Also, I wanted to play with provider-agnostic patterns to avoid vendor lock-in. Being able to A/B test a local model against OpenAI or Gemini is useful when everyone's releasing new models every week.

---

## Quick Start

I highly recommend downloading pre-built executables from the [Releases](https://github.com/jonmartin721/living-story-world/releases).

If you'd rather build from source or contribute:

```bash
git clone https://github.com/jonmartin721/living-story-world.git
cd living-story-world
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install --prefix frontend

# Start the web interface
npm run start
```

To run the full local verification pass from the repo root:

```bash
npm run verify
```

The web app opens at `http://localhost:8001`. New installs use **Ollama for local writing, with illustrations off**. There is no required paid API or subscription.

1. Install [Ollama](https://docs.ollama.com/quickstart) and download a model that fits your hardware.
2. Open **Settings → Story generation**. Ollama is listed under **Running now**. Click **Use**, choose a model and save.
3. Open **Library → New world**. Add a title and premise, then begin the story.

Already running LM Studio, llama.cpp, vLLM, KoboldCpp, or another OpenAI-compatible server? If it uses its usual port, it is in the same list. For a different port or a server on another computer, choose **Local OpenAI-compatible server**, enter its address, such as `http://192.168.1.20:1234/v1`, and check the connection.

**Context size** is how much text the model can read at once. The app uses it to decide how much of the story to send. **Automatic** follows what the server reports, up to 32,768 tokens, and uses 8,192 for Ollama and for servers that don't report a size. You can choose more if your video memory allows it. Below 8,192 tokens the model forgets earlier parts of the story, and Settings warns you about it.

Reasoning defaults to off for faster storytelling; choose **Use server default** if your runtime does not support that parameter. Local generation never falls back to a cloud service. Ollama's cloud models are not offered, because they run on Ollama's servers. Hardware, electricity, and model licenses are still your responsibility.

For hosted generation, [Gemini](https://ai.google.dev/gemini-api/docs/pricing) offers a quota-limited free tier that requires a key. [OpenRouter](https://openrouter.ai/models) has a free models router and reaches models from many other companies with one key. Paid providers are optional and labeled in Settings. Generation stays on your selected provider, even when another key is saved. For free illustrations, choose **AI Horde** with a free account key. Community queues can be slow; requests time out after five minutes. Prompts go to volunteer workers. Anonymous keys are not supported because anonymous images are shared with a dataset.

### Local illustrations

Use **ComfyUI** with **FLUX.2 klein 4B**, which is Apache 2.0 licensed and uses about 13 GB of video memory. Put these three files in ComfyUI's `models` folder:

| File | Folder |
| --- | --- |
| [flux-2-klein-4b.safetensors](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B/resolve/main/flux-2-klein-4b.safetensors) (7.8 GB) | `diffusion_models` |
| [qwen_3_4b_fp4_flux2.safetensors](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/text_encoders/qwen_3_4b_fp4_flux2.safetensors) (3.8 GB) | `text_encoders` |
| [flux2-vae.safetensors](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/vae/flux2-vae.safetensors) (0.3 GB) | `vae` |

Start ComfyUI and click **Use** next to it in Settings. Each new character in an illustrated chapter gets a portrait, and later scenes are drawn from it, so their face stays the same. A scene can use up to four portraits, and anyone else in it follows their written looks. The portraits are in the **Lore** panel, where you can change someone's looks and draw them again.

To use another model, import an **API-format** workflow with a Save Image node and select its positive text prompt node. The app replaces that prompt and randomizes seeds, while preserving your model and image dimensions. Characters then follow their written looks only. ComfyUI's cloud API nodes can incur charges.

---

## Interface & Workflow

### 1. First-Time Setup

Open Settings to choose generation services, set defaults for new worlds, or manage connections. Reading appearance lives beside the story: four themes, three typefaces, and four text sizes apply immediately.

![Story generation settings with a local model server](screenshots/settings.jpg)

### 2. World Management

The library shows all your worlds in one place, each with its latest illustration as the cover. Search by title or premise, see chapter counts, and return to a story from its card.

![Library with six illustrated worlds](screenshots/main-page.jpg)

### 3. Creating a New World

Click "New world" to set a title, premise, story tone, art style, audience, and branching choices. Additional details let you add lore and model overrides. "Random world" in the library generates a starting point you can edit before saving.

![New world editor](screenshots/new-world.jpg)

### 4. Reading & Making Choices

A new chapter appears in the reader while the model writes it. You can read along, open another chapter, or stop it, and a stopped chapter is not saved. The reader also shows choices when enabled and an illustration when one has been generated. Chapter navigation, lore, and reading appearance are available beside the story.

![A chapter with the lore panel open](screenshots/lore.jpg)

At key moments in the story, you'll be presented with choices that influence how the narrative unfolds. Select an option to guide the direction of the next chapter, or let the app pick one for you.

You can change the latest chapter's choice until you generate the next chapter. Earlier chapters keep their established choices.

![Three choices at the end of a chapter](screenshots/make-choices.jpg)

---

## Features

- **Persistent Memory** - Each new chapter is written with the latest chapters in full, summaries and passages from older ones, and where every character is now
- **Local Models First** - Write with Ollama, LM Studio, llama.cpp, vLLM, KoboldCpp or another OpenAI-compatible server, and draw with ComfyUI, on this computer or another one on your network
- **Consistent Characters** - New characters get a portrait, and scenes are drawn from up to four of them so faces stay the same. This needs ComfyUI with FLUX.2 klein 4B
- **Optional Hosted Services** - OpenAI, Gemini and OpenRouter for writing, OpenAI and AI Horde for illustrations
- **Visual Styles** - 12 illustration styles, from storybook ink and oil painting to pixel art and film stills
- **Genre Presets** - 12 narrative presets tuned for different story types (fantasy, mystery, sci-fi, horror, etc.)
- **Live Writing** - Read a chapter while it is written and stop it at any point, with status polling to recover from a dropped connection
- **Choice System** - Choose the next chapter's direction, with changes allowed while it is still the latest chapter
- **Random Worlds** - Generator creates unique world combinations with pre-built lore
- **Web + Desktop + CLI** - Three interfaces (browser, desktop window, command-line)

---

## How It Works

### Provider Swapping

One design goal: don't get locked into a single AI provider. OpenAI might be expensive, Gemini might change its free tier, and a better local model might come out next month.

Text providers share a synchronous interface: pass chat messages to `generate()` and receive a `TextGenerationResult` with content, provider, model, and an estimated cost. For example, to use the provider and model selected in Settings:

```python
from living_storyworld.providers import get_text_provider
from living_storyworld.settings import get_api_key_for_provider, load_user_settings

settings = load_user_settings()
provider = get_text_provider(
    settings.text_provider,
    api_key=get_api_key_for_provider(settings.text_provider, settings),
)
result = provider.generate(
    [{"role": "user", "content": "Write an opening scene in a clockmaker's workshop."}],
    model=settings.default_text_model or None,
)
print(result.content)
```

`generate()` also takes `on_text`, a function that receives the reply so far while the model writes, and `schema`, a JSON schema for the reply.

Now I can A/B test providers side-by-side or switch when one goes down. Currently supports: Ollama, local OpenAI-compatible servers, OpenAI, Gemini, and OpenRouter.

Same pattern for image providers (ComfyUI, AI Horde, and OpenAI).

### State Management & Entity Graph

World state is stored as JSON files with dataclass serialization. Each world tracks:

```
worlds/<slug>/
├── config.json          # WorldConfig (editable title, theme, models, style)
├── world.json           # WorldState (mutable: characters, locations, chapters)
├── chapters/            # Generated markdown content
├── media/
│   ├── scenes/          # Scene illustrations (PNG)
│   ├── portraits/       # Character portraits (PNG)
│   └── index.json       # Media metadata registry
└── web/
    └── index.html       # Static HTML export (via build command)
```

Every chapter takes two requests. The first asks for prose only, so the model can concentrate on the story and the reader can follow along. The second reads the finished chapter and takes notes as JSON:

```json
{
  "summary": "...",
  "characters": [{"name": "...", "description": "...", "looks": "...", "status": "..."}],
  "locations": [{"name": "...", "description": "..."}],
  "image_prompt": "...",
  "choices": [{"text": "...", "description": "..."}]
}
```

The server is asked to enforce that shape where it supports JSON schemas. If the notes fail twice, the chapter is still saved and the reader shows a warning. Characters and places are merged into `WorldState` by name. A character's `status` (where they are and what is true for them now) is replaced after each chapter they appear in.

### Real-Time Progress Streaming

Chapter generation uses Server-Sent Events for live progress updates, with status polling if the connection drops:

| Request | Response |
| --- | --- |
| `POST /api/worlds/{slug}/chapters` with `{"chapter_length":"medium","no_images":true}` | `{"job_id":"..."}` starts one generation job |
| `GET /api/worlds/{slug}/chapters/stream/{job_id}` | Named SSE events: `progress` has the stage, percent, and message; `draft` has new chapter text; `complete` has the chapter; `error` has `{"error":"..."}`; `stopped` means it was stopped before it was saved |
| `GET /api/worlds/{slug}/chapters/jobs/{job_id}` | Job status (`running`, `complete`, `stopped`, or `error`) plus progress, chapter, and error fields |
| `POST /api/worlds/{slug}/chapters/jobs/{job_id}/stop` | Stops the job. Once the chapter is saved, this skips its illustration |

Listen with `addEventListener("progress", ...)` and `addEventListener("complete", ...)`, rather than `onmessage`, because the stream uses named events. The React [useEventStream hook](frontend/src/hooks/useEventStream.ts) handles terminal events and status recovery.

The backend emits structured events during generation. Reconnecting readers receive the latest status or completed chapter without starting another generation. Completed jobs stay in memory for up to 10 minutes (at most 100 results); restarting the server clears that recovery state.

### Memory System (NovelAI-Inspired)

You write these, and every chapter gets them:

1. **Memory** - World lore, background, key facts
2. **Author's Note** - Style guidance, placed after the story so far
3. **World Instructions** - Custom world-specific rules
4. **Preset** - Genre-specific guidance

The app adds as much of the story as fits the model's context size, in this order:

1. The people and places so far, with each character's current status
2. The latest chapters in full, up to three
3. Summaries of earlier chapters, starting with the three most recent and the ones related to what comes next. A chapter whose summary does not fit is listed by title
4. Up to five passages from earlier chapters that share the most distinctive words with the last chapter and the reader's choice

The search in steps 3 and 4 runs on your computer without an embedding model.

---

## Design Decisions

### Why Server-Sent Events instead of WebSockets?

Simpler server implementation and automatic reconnect handling. Generation is unidirectional (server → client), so WebSockets would be overkill. SSE gives you real-time updates without the complexity of bidirectional channels.

### Why dataclasses instead of SQLAlchemy?

JSON persistence keeps the project dependency-light and makes the world files human-readable. For a narrative tool, being able to `cat world.json` and see your entity graph is genuinely useful for debugging. Also avoids the overhead of an ORM for what's essentially a document store.

### Why FastAPI + PyWebView?

I wanted to build three interfaces (web, desktop, CLI) from one backend. FastAPI's async support made SSE easy, and PyWebView wraps the web interface for a "desktop app" feel without Electron bloat.

### Why multiple providers instead of just OpenAI?

Vendor lock-in sucks. Also, different providers have different strengths: a local model is private and has no API bill, Gemini has a free tier, and OpenRouter reaches many other companies' models with one key. Being able to compare outputs side-by-side is valuable.

---

## Visual Styles

These affect how generated images look to a very high degree.

Available illustration styles:
- `storybook-ink` - Pen and ink with soft watercolor washes
- `watercolor-dream` - Loose watercolor paintings with bleeding edges
- `gouache` - Matte paint in broad, flat brush strokes
- `oil-painting` - Classical oil paintings with visible brushstrokes
- `art-nouveau` - Flowing outlines and ornamental plants
- `linocut` - Block prints in three flat colors
- `comic-book` - Classic comic book look with halftone dots
- `noir-sketch` - Charcoal drawings in black, white and grey
- `anime` - Hand-painted anime film scenes
- `cinematic` - Film stills with shallow focus and moody light
- `pixel-rpg` - 16-bit pixel art style (classic JRPG aesthetic)
- `lowpoly-iso` - Isometric low-poly scenes

Each style is a short description of the technique, placed at the start of every picture's prompt.

---

## Narrative Presets

These affect pacing, tone, maturity level, and how the story is told. Large effect on narrative output!

Story genres:
- `cozy-adventure` - Character-driven stories with gentle stakes (think Stardew Valley)
- `epic-fantasy` - High fantasy with kingdoms, magic, and large-scale conflicts
- `solarpunk-explorer` - Hopeful eco-futurism and community building
- `whimsical-fairy-tale` - Modern fairy tales with charm and moral elements
- `noir-mystery` - Urban crime stories with cynical detectives
- `gothic-horror` - Atmospheric horror with family secrets and dread
- `cosmic-horror` - Existential stories about incomprehensible forces (Lovecraftian)
- `cyberpunk-noir` - Near-future tech noir with corporate intrigue
- `slice-of-life` - Everyday moments and character relationships
- `historical-intrigue` - Period stories with political maneuvering
- `post-apocalyptic` - Survival and rebuilding after societal collapse
- `space-opera` - Grand interstellar adventures

Each preset specifies temperature, system instructions, pacing, and content maturity level.

---

## CLI Reference

```bash
# World initialization
python3 -m living_storyworld.cli init \
  --title "World Name" \
  --theme "Theme description" \
  --style storybook-ink

# init inherits the image model from Settings; --image-model overrides it.
# Select a narrative preset when generating a chapter:

# Chapter generation
python3 -m living_storyworld.cli chapter \
  --world world-slug \
  --preset cozy-adventure

# Scene image generation
python3 -m living_storyworld.cli image scene \
  --world world-slug \
  --chapter 1

# Static HTML build (shareable export)
python3 -m living_storyworld.cli build --world world-slug

# Configuration management
python3 -m living_storyworld.cli setup

# Launch web interface
python3 -m living_storyworld.cli web --no-browser --port 8001

# Launch the desktop app
python3 -m living_storyworld.cli desktop
```

## Frontend Development

The FastAPI app serves built assets from `living_storyworld/web/`, and that directory is generated from the React/Vite app in `frontend/`.

```bash
# Install once
npm install --prefix frontend

# Run frontend tests
npm test --prefix frontend

# Build the production UI into living_storyworld/web/
npm run build --prefix frontend
```

---

## API Keys & Configuration

Local writing needs no cloud key. For optional hosted services, add a key under **Settings → Connections**; the browser only receives key-presence flags. Keys are stored in plain text in `~/.config/living_storyworld/config.json` (or `$XDG_CONFIG_HOME/living_storyworld/config.json`). The app attempts to restrict file permissions, but this is not encrypted credential storage.

If your local OpenAI-compatible server requires a key, save it under Connections or set `LOCAL_API_KEY`. Environment keys take precedence over saved keys for both connection checks and generation.

Worlds use the model chosen in Settings. To give one world its own model, open **Edit world → Additional details**. That override is only used with providers that offer the model, so switching providers in Settings never sends a model name to the wrong service. Retired Gemini models produce an actionable error instead of silently changing the story's model.

### Security Notes

This runs on localhost only by default (`127.0.0.1`). Don't expose it to the internet—there's no authentication, no rate limiting, and I haven't done a real security audit.

Some basic protections in place:
- Slug validation prevents path traversal attacks (`../../../etc/passwd` won't work)
- Illustrations are checked to be real images before they are saved, and ones from ComfyUI and AI Horde are limited to 50 MB
- HTML output is escaped to prevent XSS
- CORS is locked to localhost origins, and changes requested by other websites are refused
- Settings saves attempt owner-only file permissions (`600`); protection depends on the operating system and filesystem

Good enough for a local tool, not production-ready.

---

## Known Limitations & Future Ideas

### Current Limitations

- The local API runs one mutation per world at a time. Run a single server process; CLI writes and multiple server processes do not share this guard.
- Notes on each chapter come from the same model that wrote it, so a small model can get a name or a status wrong
- Chapter length is a target. In testing, a 31B local model wrote about 1.6 times the chosen length and a 4B one about three quarters of it
- Image generation time depends on the model, hardware, and service queue; AI Horde and ComfyUI jobs time out after five minutes.
- No built-in story branching visualization (choice tree)
- Reroll, deletion, and choice changes are limited to the latest chapter so later chapters retain their established history.
- Rerolls save a new Markdown revision and retain the prior file. Newly generated chapters include an entity snapshot; legacy chapters retain existing entity facts because historical snapshots are unavailable. There is no revision restore UI yet.

### Future Ideas

- WebSocket support for collaborative story editing
- Search the story by meaning (it matches on words now)
- Character portrait generation with consistent face models (LoRA fine-tuning?)
- Export to EPUB/PDF with embedded images
- Story branching visualization (interactive choice tree)
- Multi-user worlds (shared narrative universe)

---

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines, code style requirements, and pull request process.

**Found a bug?** Please [open an issue](https://github.com/jonmartin721/living-story-world/issues) on GitHub.

---

## License

This project is licensed under the MIT License — see [LICENSE](LICENSE) for details.
