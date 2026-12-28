# How it works

- [Memory](#memory)
- [Writing a chapter](#writing-a-chapter)
- [Versions](#versions)
- [Progress streaming](#progress-streaming)
- [Illustrations](#illustrations)
- [Narration](#narration)
- [Export](#export)
- [Search](#search)
- [Providers](#providers)
- [Files](#files)
- [Design decisions](#design-decisions)

## Memory

You write these, and every chapter gets them:

- **Things the story must remember:** background and key facts
- **Author's note:** style guidance, placed after the story so far
- **Writing instructions:** rules for this world only
- **Story type:** what kind of things happen in this genre

The app adds as much of the story as fits the model's context size, in this order:

1. The people and places so far, with each character's current status
2. The latest chapters in full, up to three
3. Summaries of earlier chapters, starting with the three most recent and the ones related to what comes next. A chapter whose summary doesn't fit is listed by title
4. Up to five passages from earlier chapters that share the most distinctive words with the last chapter and the reader's choice

The search for related chapters and passages runs on your computer and doesn't need an embedding model.

Models get things wrong when they take these notes, so you can correct them in **People**:

| Request | What it does |
| --- | --- |
| `PUT /api/worlds/{slug}/characters/{id}` with any of `{"name":"...","description":"...","looks":"...","status":"..."}` | Changes a person |
| `PUT /api/worlds/{slug}/locations/{id}` with `{"name":"...","description":"..."}` | Changes a place |
| `POST /api/worlds/{slug}/characters/{id}/join` or `/locations/{id}/join` with `{"into":"..."}` | Makes two entries one. The second keeps its details and gets the ones it has none of. `"changes":{...}` corrects the first one before that, in the same step |
| `DELETE /api/worlds/{slug}/characters/{id}` or `/locations/{id}` | Removes a person with their portrait, or a place |
| `PUT /api/worlds/{slug}/chapters/{number}/summary` with `{"summary":"..."}` | Replaces the summary of a chapter |

An old page must not undo what a newer one did, so two things are checked first:

- **The latest chapter.** Every chapter and version has a file name of its own, and `?latest=<filename>` says which one the page shows last. If it isn't the latest one anymore, the app refuses with a 409. That goes for these requests, for pictures and portraits, and for deleting a chapter and choosing a version. Writing and rewriting start a job first, and that ends with the error. Leave `latest` empty for a world without chapters. A request without `latest` is refused too, since it comes from a page of an older version
- **The text itself.** A correction can include what the page has now, as in `"shown":{"description":"..."}`. If that field is different by then, nothing changes. The body of a `DELETE` takes the same fields and `other_names`, which tells whether someone was joined into them, and `join` takes them as `into_shown` for the second entry. A picture request takes the address of the chapter's picture, and a portrait request the person's `looks` and `portrait`

For the same reason, the folder name of a deleted world isn't given to a new one.

What you've corrected is marked, so later chapters don't change it. Only a person's status moves on when they appear again. A new name isn't put into the chapters and notes that are already written. The app remembers the old one instead, so "Tomas" in a chapter still leads to Anton, and tells the model to write Anton from now on. Without that instruction, models go on with the name they find in the latest chapters.

Each chapter is saved with the people and places as they were before it and after its other versions. When you rewrite or delete a chapter or go back to a version, those come back, and your corrections are applied to them again. Someone you've corrected who isn't in the version you choose is set aside in `world.json`, for the next version or chapter they are in.

Between versions, people and places only count as the same if the notes have the same name for them, also after you've changed it. If one version has Tomas and another has Captain Tomas, a correction to the first doesn't change the second, and neither does deleting him.

A new name is refused if another person or place has it, or had it in earlier chapters. It's also refused if a version of a chapter has both that person and somebody else with the name, because they couldn't be told apart there. The same goes for the name that's left when you join two entries.

## Writing a chapter

A chapter usually takes three requests. A rewrite with a change you asked for has no plan, and the notes are asked for a second time if they can't be used:

1. **A plan.** Five lines the reader doesn't see: what the main character wants, who is in the way, what happens, what the reader learns and what changes. Without it, models tend to hint at events instead of letting them happen
2. **The chapter.** Prose only, so the model can concentrate on the story and the reader can follow along. The instructions include a short sample passage, because models follow an example better than a list of rules
3. **The notes.** The model reads the finished chapter and fills in this JSON:

```json
{
  "summary": "...",
  "characters": [{"name": "...", "description": "...", "looks": "...", "status": "..."}],
  "locations": [{"name": "...", "description": "..."}],
  "image_prompt": "...",
  "choices": [{"text": "...", "description": "..."}]
}
```

The server is asked to enforce that shape where it supports JSON schemas. If the notes fail twice, the chapter is still saved and the reader shows a warning. Characters and places are merged into `WorldState` by name. A character's `status` (where they are and what's true for them now) is replaced after each chapter they appear in.

## Versions

Only the latest chapter can be rewritten, because later ones build on it. The model gets the chapter as it is now and your note on what should change. Without a note, it starts over from the same choice.

The replaced version stays in `world.json`, together with the people and places as they were after it. Going back to a version puts those back too, so the next chapter continues from the version you chose. Portraits, edited looks and your other corrections are the exception: they always stay as they are now.

## Progress streaming

Chapters are streamed with Server-Sent Events. If the connection drops, the page checks the job's status instead:

| Request | Response |
| --- | --- |
| `POST /api/worlds/{slug}/chapters?latest=` with `{"chapter_length":"medium","no_images":true}` | `{"job_id":"..."}` starts one generation job. For a world with chapters, `latest` is the file name of its latest one. The job stays with the services Settings has at that moment. With `"services":{"text_provider":"local","text_address":"...","image_provider":"none"}` nothing starts if Settings has others, and the 409 says which |
| `GET /api/worlds/{slug}/chapters/stream/{job_id}` | Named SSE events: `progress` has the stage, percent, and message; `draft` has new chapter text; `complete` has the chapter; `error` has `{"error":"...","unsaved":"..."}`, with the text of a chapter that couldn't be saved; `stopped` means it was stopped before it was saved |
| `GET /api/worlds/{slug}/chapters/jobs/{job_id}` | Job status (`running`, `complete`, `stopped`, or `error`) plus progress, chapter, and error fields |
| `POST /api/worlds/{slug}/chapters/jobs/{job_id}/stop` | Discards the chapter, or ends it there with `{"keep":true}`. From the moment it's saved, that's refused. `{"picture":true}` skips its illustration |

Listen with `addEventListener("progress", ...)` and `addEventListener("complete", ...)`, rather than `onmessage`, because the stream uses named events. The React [useEventStream hook](../frontend/src/hooks/useEventStream.ts) handles terminal events and status recovery.

Reconnecting readers receive the latest status or completed chapter without starting another generation. Completed jobs stay in memory for up to 10 minutes (at most 100 results). Restarting the server clears them.

## Illustrations

The notes include one moment from the chapter as a picture, with everyone in it by name. Before drawing it, the app adds what each person looks like after their name.

With FLUX.2 klein in ComfyUI, anyone new gets a portrait first. The scene is then drawn with up to four portraits as reference pictures, and the prompt says which picture shows whom. Other services get the written looks only.

A person's looks are written down when they first appear and stay the same until you change them in **People**. Trousers and shoes are left out of the portrait's prompt, because they make the model draw the whole person instead of the face.

Some art styles leave blank paper around a picture. If it's on all four sides, the app cuts it off, so the picture fills the page.

A picture or portrait can be drawn again, and the one before is kept:

| Request | What it does |
| --- | --- |
| `POST /api/worlds/{slug}/images` with `{"chapter":2}` | Draws the picture of a chapter. `"prompt":"..."` draws something else than the chapter's own description |
| `PUT /api/worlds/{slug}/images/{chapter}/previous` | Swaps it with the one before |
| `POST /api/worlds/{slug}/portraits/{id}` with `{"looks":"..."}` | Draws a person, from new looks if there are any |
| `PUT /api/worlds/{slug}/portraits/{id}` | Swaps the portrait with the one before |

All four need `?latest=`, as [corrections](#memory) do. With `"services":{"image_provider":"comfyui","image_address":"..."}`, nothing is sent if Settings has another one by now, and the 409 says which. The page asks before it goes on with one outside your network.

The chapter can be read as soon as its text and notes are saved, and the picture appears when it's done. The page's background and buttons get their colors from the pictures of the world. They are shifted until text on them has enough contrast.

## Narration

A chapter is read in parts of up to 300 characters, cut between sentences. The first part is ready within a few seconds, and the next ones are made while it plays:

| Request | Response |
| --- | --- |
| `GET /api/worlds/{slug}/narration/{chapter file}` | `{"parts":[{"paragraph":0,"sentences":["..."]}]}` |
| `POST /api/worlds/{slug}/narration/{chapter file}/{index}` | `{"audio":"/worlds/...","starts":[0.0,4.2]}` for one part, with the second each sentence starts at |

Kokoro reports when it says each word, and the sentence times come from that. Other servers don't, so `starts` is `null` and the page estimates the times from the length of the sentences.

A recording's file name is a hash of its server, voice and text, so it's used again until one of them changes, even when the server is off. The recordings of a chapter are replaced when you listen in another voice, and deleted when you rewrite or delete the chapter.

## Export

A book is put together from the saved chapters and pictures each time you download it, so nothing extra is stored. The EPUB follows version 3 of the format. The web page has its pictures and its title font inside the file and needs no internet connection.

| Request | Response |
| --- | --- |
| `GET /api/worlds/{slug}/export/epub` | The book as an EPUB, or with `html` instead of `epub` as a web page |
| `GET /api/worlds/{slug}/export/cover` | The cover, as a JPEG picture |

Both take `cover_chapter`, the number of the chapter whose illustration goes on the cover. Without it, the latest one is used. The panel under the picture gets a dark shade of the color that stands out in it. The title font only has Latin letters, so a title in another alphabet gets a font of your system. Arabic, Hebrew, Thai and Indian titles are left off the cover, and without a picture the book has none. The language of the book is guessed from its text. `characters=false` leaves out the characters at the end of the book.

## Search

**Ctrl+K** looks through the titles, people, places and chapter texts of every world. It reads the files each time, so there's no index to keep up to date.

## Providers

Text providers share a synchronous interface: pass chat messages to `generate()` and receive a `TextGenerationResult` with content, provider, model and an estimated cost. For example, to use the provider and model selected in Settings:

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

Image providers follow the same pattern. One that can copy people from pictures says so with `takes_references`.

## Files

Worlds are plain files in `worlds/`:

```
worlds/<slug>/
├── config.json          # WorldConfig (editable title, theme, models, style)
├── world.json           # WorldState (mutable: characters, locations, chapters)
├── reading.json         # Where the reader is
├── chapters/            # Generated markdown content
└── media/
    ├── scenes/          # Scene illustrations (PNG)
    ├── portraits/       # Character portraits (PNG)
    ├── narration/       # Recordings of chapters read aloud (MP3)
    └── small/           # Small copies of the pictures (JPEG)
```

## Design decisions

### Why Server-Sent Events instead of WebSockets?

Updates only go one way, from the server to the page, so WebSockets would be overkill. Server-Sent Events are simpler on the server and browsers reconnect on their own.

### Why dataclasses instead of SQLAlchemy?

Plain JSON keeps the dependencies light and the world files readable. Being able to `cat world.json` and see every character and place helps a lot when debugging, and an ORM would be overhead for what is really a document store.

### Why FastAPI + PyWebView?

I wanted the web app, desktop app and command line to share one backend. FastAPI's async support made streaming easy, and PyWebView puts the web app in its own window without the size of Electron.

### Why support several providers?

Vendor lock-in sucks, and each one is good at something different. A local model is private and has no API bill, Gemini has a free tier, and OpenRouter reaches many other companies' models with one key.
