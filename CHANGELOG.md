# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.2.1] - 2026-12-28

### Fixed
- **New picture** and **New portrait** ask before they use a service outside your network that was chosen in another window, as chapters already did. Changing the text size or the voice no longer makes a window use that service without asking
- Once you agree to another service, the app doesn't ask again for every chapter from that window
- A window that still shows an older picture or portrait can no longer replace the newer one, or draw over looks you've corrected since. It shows what is there now instead
- Settings shows what was changed in another window

## [3.2.0] - 2026-12-28

### Added
- Correct what the story remembers. In **People** you can change or delete a person or a place, join two entries for the same person, and rewrite the summary of a chapter. The next chapters are written with your corrections, and they stay when you rewrite a chapter or go back to a version
- The command line can choose the service that writes and the one that draws, pick what happens next, and set the story type of a new world
- Settings shows which API keys come from the environment, and where your worlds are saved
- The licenses of the packages and fonts in the app, with a link at the bottom of Settings
- On a phone, the player has a menu to change the voice and speed and to skip paragraphs

### Changed
- Worlds made on the command line end their chapters with a choice, as in the app, and take their art style from Settings. The next chapter waits until you choose, where it used to pick one at random. Add `--choice random` to keep that, or `--no-choices` when you make the world
- `setup` on the command line only asks for an API key when the service you choose needs one
- A chapter is recorded a little ahead of where you listen, and not while it's paused. Before, starting it recorded all of it

### Fixed
- On Windows, the app no longer stops answering until you restart it when a page gives up on a connection too early
- The downloaded app keeps its worlds next to itself, wherever it's started from. A library it already has in the folder it's started from is still found
- An API key that is set in the environment is no longer copied into the settings file or removed from use by **Delete all keys**. A new key that couldn't be saved is no longer used
- Mistakes on the command line are explained in a sentence instead of a Python traceback, and `use` no longer accepts a world with the wrong capitals
- A picture that is drawn again on the command line can be undone in the app. Asking for one for a chapter that doesn't exist no longer draws anything
- A page that was left open can no longer change or delete a newer chapter, or a new world with the name of a deleted one. After an update, it asks you to reload it
- When a chapter can't be saved, its text really can be copied now, and it stays there when you try again. The command line shows it
- A chapter is written and illustrated by the services you had when you asked for it. If Settings changed meanwhile, also in another window, the app asks before it sends the chapter to another service outside your network. It also asks when you try a chapter again
- Chapters that were still waiting when you update from an older version aren't written by themselves, because they don't say which service they were for
- A chapter can no longer be saved after you chose to discard it. Once it's being saved, there's no **Stop** button
- Two copies of the app that make a world with the same name at the same moment no longer damage each other's
- Folders you made yourself in `worlds`, such as `.deleted-backup`, are no longer cleaned up with the app's own leftovers
- Pictures that were replaced twice are deleted, where they used to stay on disk for good
- If the file of a chapter is missing, the reader says where it should be
- Deleting a chapter no longer fails when Windows or macOS has put a file of its own next to one of its pictures
- People are found in the description of a picture when their name is in capitals or in a language without spaces, so they are drawn with their own looks
- One very long description no longer keeps everyone else out of what the model is told
- When you rewrite a chapter or go back to a version, nobody gets the looks and portrait of someone with a similar name anymore

Local models:
- Nothing is sent to an Ollama model when the app can't tell whether it runs on your computer or on Ollama's servers, and such models are no longer listed when Ollama is added as another local server
- Everything the app sends now fits in the context size of the model, with long notes, many people or a long chapter. When your own notes and instructions take up too much of it, the app says so
- When a server says that it stopped because of an error, the chapter counts as cut off instead of finished. A model that only reasons and never writes is stopped
- When you switch to a server that isn't running yet, the app no longer asks it for the model of the server before
- On the first start, the app no longer replaces an Ollama address you chose, and a server without models has no **Use** button
- A random idea comes from the service you had when you asked for it

Listening and exported books:
- An error from the speech server is no longer saved as if it was a recording
- A chapter is read in one voice when you didn't choose one, and long sentences in every language are split before they are too long for the server
- An exported book says which language it's in, and Arabic and Hebrew are written from right to left
- Covers show titles in more alphabets, and long words no longer run off them
- A book has the same identity after you rewrite its first chapter, so a bookshelf replaces it instead of adding another

Pictures:
- The FLUX.2 klein files are found in every folder of ComfyUI
- Small pictures are no longer enlarged and blurred in the library

The interface:
- Fields have an edge you can see, and small text is readable in the colors of every picture
- **Join**, **Delete** and **Discard** are readable in the light colors
- Very long titles no longer go behind the buttons at the top of the library
- A message no longer covers the menu for text and colors
- On a small screen, the number and arrow keys no longer choose or turn anything on the page behind **People**
- Search marks words such as "Straße" when you look for "strasse"
- Screen readers read the fields in Settings without the text of the button beside them

The desktop app and the command line:
- The desktop app finishes what it's doing before it closes, and says at once when it can't start instead of after 30 seconds
- A setting in the settings file that isn't one of the choices goes back to its default
- The command line explains how to rename a world folder it can't open, and which ports exist

### Removed
- The `tick` command, which only added to a number that nothing used

## [3.1.0] - 2026-12-27

### Added
- Read a sample story on the first start, before you have a model. Once you have one, you can go on with it
- The app keeps looking for a model server until you have one. Before, it only looked while there were no worlds

## [3.0.1] - 2026-12-27

### Added
- The library lists worlds that can't be opened, with the reason and the folder they are in
- Chapters for several worlds can wait at once. All of them are shown, you can take each one back, and when one fails the others wait until you've seen why

### Fixed

Your files:
- Deleting a world that was copied in the file manager no longer deletes the original
- The app, a second copy of it and the command line can't change the same world at the same time
- Deleting a world in one tab while a chapter is written in another no longer leaves half of it behind. If another program has one of its files open, the app says so
- When a model stops in the middle of a chapter, the app keeps the text up to the last full sentence and tells you that it ends early
- When a chapter can't be saved, for example because the disk is full, you can still copy its text
- A damaged setting or bookmark no longer keeps the app or a world from opening
- The desktop app asks before it closes while a chapter is being written

Privacy:
- A chapter stays with the services it began with. If you switched to a hosted service while a local model was writing, the finished chapter used to be sent there for its summary
- Ollama's cloud models are no longer offered or picked as local ones, even when a copy has another name

Everyday use:
- A server without models is no longer shown as in use, and the first start tells you to download one
- Changing a server's address no longer keeps a model that the new server doesn't have
- A random idea keeps what you type while it's being made, and always follows the audience you chose
- Worlds can have titles in any script, and long titles and names fit on the page
- A new character no longer gets the face of someone whose place they took in a rewritten chapter
- Kokoro's American voices say the end of words like "written" and "button" in new recordings
- The app no longer shows another program's page when that program uses its port
- A model that never stops writing is stopped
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

[Unreleased]: https://github.com/jonmartin721/living-story-world/compare/v3.2.1...HEAD
[3.2.1]: https://github.com/jonmartin721/living-story-world/compare/v3.2.0...v3.2.1
[3.2.0]: https://github.com/jonmartin721/living-story-world/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/jonmartin721/living-story-world/compare/v3.0.1...v3.1.0
[3.0.1]: https://github.com/jonmartin721/living-story-world/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/jonmartin721/living-story-world/compare/v2.2.0...v3.0.0
[2.2.0]: https://github.com/jonmartin721/living-story-world/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/jonmartin721/living-story-world/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/jonmartin721/living-story-world/compare/v1.0.2...v2.0.0
[1.0.2]: https://github.com/jonmartin721/living-story-world/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/jonmartin721/living-story-world/releases/tag/v1.0.1
