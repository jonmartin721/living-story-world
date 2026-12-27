# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- An exported web page no longer cuts off people's heads in the picture at the top

## [3.0.0] - 2026-12-26

### Added
- Write what happens next in your own words instead of picking one of the choices
- Say what should change when you rewrite a chapter, and go back to any earlier version of it
- Search for worlds, chapters, people, places and passages with Ctrl+K
- Each world takes its colors from its own pictures. You can choose dark or light colors instead
- The library opens a world where you stopped reading, and shows which ones have a chapter you haven't read
- Go back to the previous picture or portrait after drawing a new one
- Play a sample of a voice before you choose it
- Every world and chapter has its own address, so the browser's Back button and bookmarks work
- The first start uses a model server that's already running on your computer

### Changed
- New library, reader, world editor and settings, built around the pictures of each world
- Lore is now People. It opens beside the chapter and starts with the people in it
- One click on a choice starts the next chapter
- You can read a finished chapter and pick what happens next while its picture is still being drawn
- Settings are saved as soon as you change them
- The world editor shows each art style as a picture
- Pixel RPG pictures now look like pixel art, and low-poly isometric ones are seen from above
- New people have more varied names, and chapters end on an event instead of explaining the choice
- Each choice comes with a short remark, such as "The lock is new", instead of a list of risks
- Pictures fill the page. The blank paper that some art styles leave around them is cut off
- The library loads small copies of the pictures, so it opens faster

### Removed
- "Pick for me". Pick a choice or write your own

### Fixed
- Portraits show the face up close, even when someone's looks mention trousers or shoes
- The desktop app remembers the chapter length and whether to draw pictures after you close it
- Picking a choice in a tab that's out of date no longer continues from the wrong chapter
- On Windows, saving no longer fails when another program has the file open for a moment
- The log no longer shows an error when the app looks for a server and there isn't one

## [2.2.0] - 2026-12-26

### Added
- Export a world as an EPUB or as a web page in one file, with its illustrations, characters and a cover made from the illustration you choose. It's under World details, and on the command line it's `export`

### Changed
- Better writing. The model plans each chapter before it writes it, and the instructions are new: plain prose, people who want something and talk like people, and events that change things
- All 12 story types describe what happens in the story. How it is written no longer depends on them

### Removed
- The `build` command, which only made a list of chapters. Use `export --format html` instead

## [2.1.0] - 2026-12-26

### Added
- Listen to a chapter with Kokoro or another speech server on your computer or network. The sentence being read is marked, and you can skip by paragraph and change the voice and speed

## [2.0.0] - 2026-12-26

Local models can now write and illustrate a whole story, so this version is built around them. With local models, your stories and pictures stay on your own machines. Hosted services are optional.

### Added
- Local writing with Ollama or any OpenAI-compatible server, on this computer or another one on your network
- Local illustrations with ComfyUI. It needs no workflow if FLUX.2 klein 4B is installed
- Portraits of the characters in Lore. With FLUX.2 klein, new characters get one when a chapter is illustrated, and scenes are drawn from up to four of them so faces stay the same. With other services, draw them yourself
- Settings lists the model servers and ComfyUI running on this computer, so you can switch to one without typing its address
- Read a chapter while it is written, and stop it at any point
- Context size for local models. It follows the server unless you choose one, and the app warns you when it is too small to remember the story
- Lore shows where each character is now
- Characters look the same from one illustration to the next. The app notes their age, build, face and clothes when they first appear and adds them to every picture they are in
- Gouache, linocut, anime and cinematic illustration styles
- "Pick for me" when you don't want to choose what happens next

### Changed
- New reader, library and settings. A world's latest illustration is its cover in the library
- Each new chapter is written with the latest chapters in full, plus summaries and passages from older ones
- Chapters are written as plain prose first. The summary, choices and character updates are read from the finished chapter
- Chapters use plainer language with more dialogue, and the main character no longer has the same name in most worlds
- New worlds offer choices at the end of each chapter unless you turn them off, and the next chapter waits for you to pick one
- Worlds follow the model in Settings unless you give them their own, and a world's own model is only used with providers that offer it
- The app stays on the provider you chose. It used to switch to another one with a saved key when a request failed

### Removed
- The terminal UI and its `play` command. `python -m living_storyworld` now opens the web app
- Groq, Together AI, Hugging Face, Replicate, fal.ai and Pollinations. If you used one of them, the app goes back to Ollama for writing or to no illustrations until you choose another service in Settings. OpenRouter also runs models on Groq and Together AI

### Fixed
- A failed illustration no longer loses the finished chapter
- Illustrations no longer come with garbled captions and titles, and each style looks like itself
- Errors show the cause, such as a rejected key or a model server that isn't running
- The `--preset` and `--focus` options of the `chapter` command work
- Other websites can't change your settings while the app is running
- The desktop app starts when its output is sent to a file, and has its own icon

## [1.0.2] - 2025-11-13

### Changed
- Improved code clarity and maintainability

## [1.0.1] - 2025-11-12

### Added
- Initial tagged release
- Pre-built executables for Linux, macOS, and Windows

[Unreleased]: https://github.com/jonmartin721/living-story-world/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/jonmartin721/living-story-world/compare/v2.2.0...v3.0.0
[2.2.0]: https://github.com/jonmartin721/living-story-world/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/jonmartin721/living-story-world/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/jonmartin721/living-story-world/compare/v1.0.2...v2.0.0
[1.0.2]: https://github.com/jonmartin721/living-story-world/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/jonmartin721/living-story-world/releases/tag/v1.0.1
