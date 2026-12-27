# Reference

- [Local models](#local-models)
- [ComfyUI workflows](#comfyui-workflows)
- [Speech servers](#speech-servers)
- [Hosted services](#hosted-services)
- [API keys and settings](#api-keys-and-settings)
- [Story types](#story-types)
- [Command line](#command-line)
- [Security](#security)
- [Known limits](#known-limits)

## Local models

**Context size** is how much text the model can read at once. The app uses it to decide how much of the story to send. **Automatic** follows what the server reports, up to 32,768 tokens, and uses 8,192 for Ollama and for servers that don't report a size. You can choose more if your video memory allows it. Below 8,192 tokens the model forgets earlier parts of the story, and Settings warns you about it.

**Reasoning** is off by default because chapters are written faster without it. Some models think anyway, and Muse Glimmer 1.5 is one of them. Choose **Low** for it: in testing with llama.cpp, a chapter and its notes took about 25 seconds instead of 107. Choose **Use server default** if your server doesn't support that setting.

**Other computers and ports** work too. Choose **Local OpenAI-compatible server** and enter the address, such as `http://192.168.1.20:1234/v1`.

Local writing never falls back to a cloud service. Ollama's cloud models aren't offered, because they run on Ollama's servers. Check a model's license before you publish what it writes.

## ComfyUI workflows

The app draws with FLUX.2 klein 4B unless you import a workflow. Export yours from ComfyUI in API format. It needs a Save Image node.

After you select its positive prompt node, the app replaces that prompt and the seeds, and leaves the model and image size alone. ComfyUI's cloud API nodes can incur charges.

## Speech servers

The app looks for Kokoro at `http://127.0.0.1:8880/v1`. If yours is somewhere else, enter its address under **Narration** in Settings. It has to be on this computer or your own network.

Other servers work if they have the OpenAI speech API (`/v1/audio/speech`) and list their voices at `/v1/audio/voices`. Only Kokoro says when each word is spoken, so with other servers the marked sentence can be a little early or late.

Kokoro also has a version for NVIDIA graphics cards, but the one for processors is fast enough. A 16-core desktop processor read a 3-minute chapter in 17 seconds, and in 80 seconds while other programs kept it busy.

## Hosted services

The app only uses the service you selected, even when a key for another one is saved.

- [**Gemini**](https://ai.google.dev/gemini-api/docs/pricing) has a free tier with limited use. It needs a key
- [**OpenRouter**](https://openrouter.ai/models) reaches models from many other companies with one key, and some of them are free
- **OpenAI** is paid
- **AI Horde** draws illustrations for free with an account key. Volunteers' computers do the work, so they receive your prompts and the queue can be slow. Requests time out after five minutes. Anonymous keys aren't supported, because anonymous images are shared with a dataset

## API keys and settings

Local writing needs no cloud key. For optional hosted services, add a key in **Settings**, under **API keys**; the browser is only told whether a key is saved. Keys are stored in plain text in `~/.config/living_storyworld/config.json` (or `$XDG_CONFIG_HOME/living_storyworld/config.json`). The app tries to limit who can read that file, but the keys aren't encrypted.

If your local OpenAI-compatible server requires a key, save it under **API keys** or set `LOCAL_API_KEY`. A key set in the environment is used before a saved one, and Settings shows which variable it comes from.

Worlds use the model chosen in Settings. To give one world its own model, open **Edit world** and then **More details**. That override is only used with providers that offer the model, so switching providers in Settings never sends a model name to the wrong service. If a Gemini model has been retired, the app says so and doesn't switch models for you.

## Story types

- `cozy-adventure` - Small dangers, good company and something to eat
- `noir-mystery` - Someone is lying, someone needs money
- `epic-fantasy` - Kings, armies and old magic, seen from the ground
- `solarpunk-explorer` - People who build, repair and argue about it
- `gothic-horror` - An old house, a family and what one of them knows
- `space-opera` - Crews, debts and politics among the stars
- `slice-of-life` - Work, friends, family and what they don't say
- `cosmic-horror` - Sensible people measure something that can't be true
- `cyberpunk-noir` - Rented lives, worn tech and a job that pays too well
- `whimsical-fairy-tale` - Odd rules, talking animals and binding promises
- `post-apocalyptic` - Life goes on, years after everything fell apart
- `historical-intrigue` - Letters, debts and marriages decide who has power

Each one tells the model what kind of things happen in the story.

## Command line

The command line comes with the source, not with the downloads. It uses the same worlds and settings as the app, so you can write in one and read in the other. The services you choose have to be running, with a model loaded or the ComfyUI files in place. Run it from the `living-story-world` folder:

```bash
# What writes and what draws. Without options, this only shows it.
python -m living_storyworld setup --text-provider ollama --image-provider comfyui

# A new world becomes the current one, which the other commands use
python -m living_storyworld init --title "The Blue Door" --theme "A hotel with one room too many"

# A chapter and its picture. From the second one on, say what happens next
python -m living_storyworld chapter
python -m living_storyworld chapter --choice 2

# Another picture for a chapter
python -m living_storyworld image scene --chapter 1

# A book, as .epub or .html
python -m living_storyworld export --output blue-door.epub

# Your current world, and going on with another one
python -m living_storyworld info
python -m living_storyworld use the-blue-door
```

`--choice` takes the number of a choice, `random`, or your own words in quotes. A script can always add `--choice random`: it does nothing when there is nothing to choose. For a world without choices, add `--no-choices` to `init`.

`python -m living_storyworld --help` lists every command, and `--help` after a command lists its options. A setup that uses a hosted service asks for its API key.

## Security

This runs on localhost only by default (`127.0.0.1`). Don't expose it to the internet: there's no login or rate limiting, and it hasn't had a security audit.

Some basic protections are in place:

- Slug validation prevents path traversal attacks (`../../../etc/passwd` won't work)
- Illustrations are checked to be real images before they are saved, and ones from ComfyUI and AI Horde are limited to 50 MB
- HTML output is escaped to prevent XSS
- CORS is locked to localhost origins, and changes requested by other websites are refused
- The settings file is saved with owner-only permissions (`600`) where the operating system supports it

## Known limits

- Only one change per world runs at a time. A second copy of the app or the command line has to wait until it's done. Some network drives don't support this, so don't open worlds on them twice
- Notes on each chapter come from the same model that wrote it, so a small model can get a name or a status wrong
- The sample was written by Muse Glimmer 1.5 30B and illustrated by FLUX.2 klein 4B. Its pictures are the best of several, and details in the text that didn't match were corrected by hand
- Chapter length is a target. In testing, Muse Glimmer 1.5 30B wrote between 0.8 and 1.4 times the chosen length
- ComfyUI and AI Horde pictures time out after five minutes
- The narrator reads everyone in the same voice
- Only the latest chapter can be rewritten or deleted, or have its choice changed, because later chapters build on it
- Chapters from version 1 have no record of the characters at that point, so rewriting one keeps the facts it added
