import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { App } from "./App";
import { api } from "./api/client";
import { ServicesChanged } from "./api/errors";
import type {
  ChapterSummary,
  Services,
  WorldDetail,
  WorldSummary,
} from "./api/types";
import { servicesOf } from "./features/settings/services";
import { go } from "./hooks/useRoute";
import { FakeAudio } from "./testing/fakeAudio";
import { FakeStream } from "./testing/fakeStream";
import { chapter, colors, detail, settings, summary } from "./testing/samples";

vi.mock("./api/client");

let saved: typeof settings;
let worlds: WorldSummary[];
let details: Record<string, WorldDetail>;

const click = (role: string, name: string | RegExp) =>
  fireEvent.click(screen.getByRole(role, { name }));
const choices = [
  { id: "stay", text: "Stay" },
  { id: "run", text: "Run" },
];
const withPicture = { no_images: false, chapter_length: "medium" as const };
const textOf = (slug: string, number: number) => `Text ${number} of ${slug}.`;
const open = async (slug: string, number?: number) => {
  go({ page: "read", slug, chapter: number });
  render(<App />);
  await screen.findByText(
    textOf(slug, number ?? details[slug].reading!.chapter),
  );
};

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  FakeStream.all = [];
  vi.stubGlobal("EventSource", FakeStream);
  vi.stubGlobal("Audio", FakeAudio);
  go({ page: "library" }, { replace: true });

  saved = { ...settings };
  worlds = [summary("Harbor"), summary("Forest")];
  details = { Harbor: detail("Harbor"), Forest: detail("Forest") };
  vi.mocked(api.listWorlds).mockImplementation(async () => worlds);
  vi.mocked(api.getWorld).mockImplementation(async (slug) => details[slug]);
  vi.mocked(api.getChapterContent).mockImplementation(async (slug, number) => ({
    content: textOf(slug, number),
  }));
  vi.mocked(api.getSettings).mockImplementation(async () => saved);
  vi.mocked(api.updateSettings).mockImplementation(async (change) => {
    saved = { ...saved, ...change };
    return { message: "Saved" };
  });
  vi.mocked(api.getProviders).mockResolvedValue({
    text: {},
    image: {},
    reviewed_on: "2026-12-01",
  });
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [],
    comfyui: [],
    speech: [],
  });
  vi.mocked(api.saveReading).mockResolvedValue(undefined);
  vi.mocked(api.getCurrentChapterJob).mockResolvedValue(null);
  vi.mocked(api.startChapterGeneration).mockImplementation(
    async (_slug, _latest, { services, ...options }) => {
      const now = servicesOf(saved, options);
      if (services && JSON.stringify(services) !== JSON.stringify(now))
        throw new ServicesChanged("Settings changed.", now);
      return { job_id: "job" };
    },
  );
  const draw = async (services: Services) => {
    const { image_provider, image_address } = servicesOf(saved, withPicture);
    if (
      services.image_provider !== image_provider ||
      services.image_address !== image_address
    )
      throw new ServicesChanged("Settings changed.", {
        image_provider,
        image_address,
      });
  };
  vi.mocked(api.regenerateImage).mockImplementation(
    (_world, _number, services) => draw(services),
  );
  vi.mocked(api.drawPortrait).mockImplementation(
    (_world, _id, _looks, services) => draw(services),
  );
  vi.mocked(api.stopChapterJob).mockResolvedValue({ message: "Stopping" });
});
afterEach(() => vi.unstubAllGlobals());

const onNarrowScreen = () =>
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query) =>
      ({
        matches: query.includes("max-width: 1100px"),
        addEventListener() {},
        removeEventListener() {},
      }) as unknown as MediaQueryList,
  );

it("can try again when the app does not answer at first", async () => {
  vi.mocked(api.listWorlds).mockRejectedValueOnce(new Error("Not answering"));
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Not answering");
  click("button", "Try again");
  expect(
    await screen.findByRole("heading", { name: "Harbor", level: 1 }),
  ).toBeInTheDocument();
});

describe("the library without worlds", () => {
  beforeEach(() => {
    details.Harbor = detail("Harbor");
    worlds = [];
    vi.mocked(api.getSample).mockResolvedValue({
      picture: "/api/sample/picture",
      colors: { ...colors, dark: ["#321", ...colors.dark.slice(1)] },
    });
  });

  it("opens the sample at its first chapter", async () => {
    vi.mocked(api.openSample).mockImplementation(async () => {
      worlds = [summary("Harbor")];
      return { slug: "Harbor" };
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Read a sample" }));
    expect(document.documentElement.style.getPropertyValue("--ground")).toBe("#321");
    click("button", "Read a sample");
    expect(await screen.findByText("Text 1 of Harbor.")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/worlds/Harbor/1");
    expect(api.openSample).toHaveBeenCalledTimes(1);
  });

  it("doesn't leave a page that was opened while the sample was copied", async () => {
    let copied = (_: { slug: string }) => {};
    vi.mocked(api.openSample).mockReturnValue(
      new Promise((resolve) => (copied = resolve)),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Read a sample" }));
    click("link", "New world");
    worlds = [summary("Harbor")];
    await act(async () => copied({ slug: "Harbor" }));
    expect(window.location.hash).toBe("#/new");
    act(() => go({ page: "library" }));
    expect(await screen.findByRole("heading", { name: "Harbor", level: 1 })).toBeInTheDocument();
  });

  it("finds the model server that is started after reading the sample", async () => {
    vi.mocked(api.openSample).mockImplementation(async () => {
      worlds = [summary("Harbor")];
      return { slug: "Harbor" };
    });
    const { unmount } = render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Read a sample" }));
    await screen.findByText("Text 1 of Harbor.");
    unmount();
    vi.mocked(api.getLocalServers).mockResolvedValue({
      text: [
        {
          provider: "local",
          name: "llama.cpp",
          base_url: "http://127.0.0.1:8080/v1",
          models: [{ id: "story-model", context_tokens: 32768, automatic_tokens: 32768, loaded: true }],
        },
      ],
      comfyui: [],
      speech: [],
    });
    render(<App />);
    expect(
      await screen.findByText("llama.cpp is running. It writes the next chapters."),
    ).toBeInTheDocument();
    expect(saved).toMatchObject({ text_provider: "local", default_text_model: "story-model" });
  });

  it("says why the sample could not be opened", async () => {
    const problem = "The sample could not be copied to your worlds: Access is denied";
    vi.mocked(api.openSample).mockRejectedValue(new Error(problem));
    render(<App />);
    const read = await screen.findByRole("button", { name: "Read a sample" });
    read.focus();
    fireEvent.click(read);
    expect(await screen.findByText(problem)).toBeInTheDocument();
    expect(read).toHaveFocus();
    fireEvent.click(read);
    await waitFor(() => expect(api.openSample).toHaveBeenCalledTimes(2));
  });

  it("still leads to a new world when the sample is missing", async () => {
    vi.mocked(api.getSample).mockRejectedValue(new Error("Not found"));
    render(<App />);
    expect(await screen.findByRole("link", { name: "New world" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Read a sample" })).toBeNull();
    expect(screen.queryByText("Not found")).toBeNull();
  });
});

describe("opening a world", () => {
  it("goes on where reading stopped", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "Continue" }));
    expect(await screen.findByText("Text 1 of Harbor.")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/worlds/Harbor/1");
    expect(document.title).toBe("Chapter 1, Harbor");
  });

  it("shows the latest chapter when the wanted one is gone", async () => {
    go({ page: "read", slug: "Harbor", chapter: 9 });
    render(<App />);
    expect(await screen.findByText("Text 2 of Harbor.")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/worlds/Harbor/2");
  });

  it("starts at the end after such a jump, and at the top later", async () => {
    go({ page: "read", slug: "Harbor", chapter: 9 });
    render(<App />);
    await screen.findByText("Text 2 of Harbor.");
    const place = () =>
      (vi.mocked(window.scrollTo).mock.lastCall![0] as ScrollToOptions).top;
    await waitFor(() => expect(place()).not.toBe(0));
    click("link", "Chapter 1");
    await screen.findByText("Text 1 of Harbor.");
    click("link", "Chapter 2");
    await screen.findByText("Text 2 of Harbor.");
    expect(place()).toBe(0);
  });

  it("lists the chapters under the title of the world", async () => {
    await open("Harbor");
    click("button", "Harbor: chapters and more");
    const list = within(screen.getByRole("navigation", { name: "Chapters" }));
    expect(list.getByRole("link", { current: "page" })).toHaveTextContent(
      "Chapter 1",
    );
    fireEvent.click(list.getByRole("link", { name: "Chapter 2" }));
    expect(await screen.findByText("Text 2 of Harbor.")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Chapters" })).toBeNull();
  });

  it("moves between chapters with the arrow keys and the browser", async () => {
    await open("Harbor");
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(await screen.findByText("Text 2 of Harbor.")).toBeInTheDocument();
    act(() => window.history.back());
    expect(await screen.findByText("Text 1 of Harbor.")).toBeInTheDocument();
  });

  it("leaves selecting text with the arrow keys to the browser", async () => {
    await open("Harbor");
    fireEvent.keyDown(document.body, { key: "ArrowRight", shiftKey: true });
    expect(window.location.hash).toBe("#/worlds/Harbor/1");
  });

  it("opens other pages at the top", async () => {
    await open("Harbor");
    vi.mocked(window.scrollTo).mockClear();
    click("link", "Library");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveFocus();
    expect(window.scrollTo).toHaveBeenCalledWith(
      expect.objectContaining({ top: 0 }),
    );
  });

  it("goes back to the same place in the library", async () => {
    render(<App />);
    const link = await screen.findByRole("link", { name: "Forest" });
    const scrolled = vi.spyOn(window, "scrollY", "get").mockReturnValue(700);
    fireEvent.click(link);
    scrolled.mockRestore();
    await screen.findByText("Text 1 of Forest.");
    act(() => window.history.back());
    await screen.findByRole("heading", { name: "Harbor", level: 1 });
    expect(window.scrollTo).toHaveBeenLastCalledWith(
      expect.objectContaining({ top: 700 }),
    );
  });

  it("ignores the late answer for a world that was left", async () => {
    let answer = () => {};
    vi.mocked(api.getWorld).mockImplementation((slug) =>
      slug === "Harbor"
        ? new Promise((resolve) => (answer = () => resolve(details.Harbor)))
        : Promise.resolve(details[slug]),
    );
    go({ page: "read", slug: "Harbor" });
    render(<App />);
    await waitFor(() => expect(api.getWorld).toHaveBeenCalled());
    act(() => go({ page: "read", slug: "Forest" }));
    await screen.findByText("Text 1 of Forest.");
    await act(async () => answer());
    expect(screen.getByText("Text 1 of Forest.")).toBeInTheDocument();
  });

  it("leaves the arrow keys to a field", async () => {
    await open("Harbor", 2);
    fireEvent.keyDown(
      screen.getByRole("textbox", { name: "Write what happens next" }),
      { key: "ArrowLeft" },
    );
    expect(screen.getByText("Text 2 of Harbor.")).toBeInTheDocument();
  });

  it("can start a world that has no chapters", async () => {
    details.Harbor = detail("Harbor", { chapters: [], reading: null });
    go({ page: "read", slug: "Harbor" });
    render(<App />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Write the first chapter" }),
    );
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenCalledWith(
        "Harbor",
        "",
        expect.objectContaining({ choice_id: undefined }),
      ),
    );
  });

  it("offers a way back from a world that can't be loaded", async () => {
    vi.mocked(api.getWorld).mockRejectedValue(new Error("World not found"));
    go({ page: "read", slug: "Gone" });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "World not found",
    );
    click("button", "Library");
    expect(
      await screen.findByRole("heading", { name: "Harbor", level: 1 }),
    ).toBeInTheDocument();
  });
});

describe("changing how the text looks", () => {
  it("shows the change at once and keeps it", async () => {
    await open("Harbor");
    click("button", "Text and colors");
    click("radio", "Light");
    const { style } = document.documentElement;
    expect(style.colorScheme).toBe("light");
    expect(style.getPropertyValue("--ground")).toBe("#fff");
    expect(api.updateSettings).toHaveBeenCalledWith({ reader_colors: "light" });
    expect(await screen.findByRole("radio", { name: "Light" })).toBeChecked();
  });

  it("takes it back when it can't be saved", async () => {
    vi.mocked(api.updateSettings).mockRejectedValue(new Error("Disk is full"));
    await open("Harbor");
    click("button", "Text and colors");
    click("radio", "Large");
    expect(await screen.findByRole("alert")).toHaveTextContent("Disk is full");
    expect(screen.getByRole("radio", { name: "Medium" })).toBeChecked();
  });

  it("doesn't fall back to the change before the latest one", async () => {
    await open("Harbor");
    click("button", "Text and colors");
    let answer = () => {};
    vi.mocked(api.getSettings).mockImplementationOnce(() => {
      const before = { ...saved };
      return new Promise((resolve) => (answer = () => resolve(before)));
    });
    await act(async () => click("radio", "Large"));
    vi.mocked(api.updateSettings).mockReturnValueOnce(new Promise(() => {}));
    await act(async () => click("radio", "Extra large"));
    await act(async () => answer());
    expect(screen.getByRole("radio", { name: "Extra large" })).toBeChecked();
  });

  it("works while browser storage is blocked", async () => {
    const blocked = () => {
      throw new Error("Blocked");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
    try {
      await open("Harbor");
      click("button", "Text and colors");
      click("radio", "Dark");
      expect(document.documentElement.style.colorScheme).toBe("dark");
    } finally {
      vi.restoreAllMocks();
    }
  });
});

describe("writing", () => {
  const progress = (stage: string, message: string, number = 3) =>
    act(() =>
      FakeStream.latest.emit("progress", {
        stage,
        percent: 40,
        message,
        number,
      }),
    );
  const write = (text: string) =>
    act(() => FakeStream.latest.emit("draft", { text, append: true }));
  /** The app has saved the chapter. */
  const store = (slug: string, next: ChapterSummary) => {
    const { chapters, state } = details[slug];
    details[slug] = {
      ...details[slug],
      state: { ...state, next_chapter: next.number + 1 },
      chapters: [...chapters.filter((item) => item.number !== next.number), next],
    };
  };
  const finish = (next: ChapterSummary & { warning?: string }) =>
    act(async () => FakeStream.latest.emit("complete", next));
  /** A chapter from before the page was opened. */
  const running = (number: number, stage: "text" | "image") => ({
    job_id: "earlier",
    status: "running" as const,
    progress: { stage, percent: 20, message: "80 words", number },
    text: "",
    chapter: null,
    error: null,
    unsaved: null,
  });
  const start = async () => {
    details.Harbor.chapters = [chapter(1), chapter(2, { choices })];
    await open("Harbor", 2);
    click("button", "Run");
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
  };

  it("starts with the picked choice and follows the new chapter", async () => {
    await start();
    expect(api.startChapterGeneration).toHaveBeenCalledWith("Harbor", "chapter-0002.md", {
      no_images: false,
      chapter_length: "medium",
      services: {
        text_provider: "ollama",
        text_address: "http://127.0.0.1:11434/v1",
        image_provider: "none",
        image_address: "",
      },
      choice_id: "run",
      own_choice: undefined,
    });
    expect(window.location.hash).toBe("#/worlds/Harbor/3");
    expect(window.scrollTo).toHaveBeenLastCalledWith(
      expect.objectContaining({ top: 0 }),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    expect(screen.getByText("Writing the chapter")).toHaveRole("status");
    progress("text", "4 words");
    write("# Chapter 3: The Lantern\n\nBryn climbed the pier.");
    expect(
      screen.getByRole("heading", { name: "The Lantern", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText("Bryn climbed the pier.")).toBeInTheDocument();
    expect(screen.getByText("4 words")).toBeInTheDocument();
  });

  it("writes on with the reader's own words", async () => {
    await open("Harbor", 2);
    click("radio", "Short");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Write what happens next" }),
      { target: { value: " The bell rings. " } },
    );
    click("button", "Write");
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenCalledWith(
        "Harbor",
        expect.any(String),
        expect.objectContaining({
          own_choice: "The bell rings.",
          chapter_length: "short",
        }),
      ),
    );
  });

  it("shows the chapter with its choices while its picture is drawn", async () => {
    await start();
    write("# The Lantern\n\nBryn climbed.");
    store("Harbor", chapter(3, { title: "The Lantern", choices }));
    progress("image", "Drawing the scene");
    expect(await screen.findByText("Text 3 of Harbor.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stay" })).toBeEnabled();
    click("button", "Skip picture");
    expect(api.stopChapterJob).toHaveBeenCalledWith("Harbor", "job", {
      picture: true,
    });
  });

  it("can't be stopped once the chapter is being saved", async () => {
    await start();
    write("# The Lantern\n\nBryn climbed.");
    progress("text", "4 words");
    click("button", "Stop");
    expect(screen.getByRole("button", { name: "Discard" })).toBeEnabled();
    progress("saving", "Saving the chapter...");
    expect(screen.queryByRole("button", { name: "Discard" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  });

  it("asks before a chapter that waited goes to another service", async () => {
    details.Forest.chapters = [chapter(1), chapter(2, { choices })];
    await start();
    act(() => go({ page: "read", slug: "Forest", chapter: 2 }));
    await screen.findByText("Text 2 of Forest.");
    click("button", "Stay");
    saved = { ...saved, text_provider: "gemini", image_provider: "openai" };
    store("Harbor", chapter(3));
    await finish(chapter(3));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "It would now be written by Google Gemini and illustrated by OpenAI.",
    );
    expect(FakeStream.all).toHaveLength(1);
    // Only what the reader has seen
    saved = { ...saved, text_provider: "openai" };
    click("button", "Write it");
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "It would now be written by OpenAI.",
      ),
    );
    expect(FakeStream.all).toHaveLength(1);
    click("button", "Write it");
    await waitFor(() => expect(FakeStream.all).toHaveLength(2));
    expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
      "Forest",
      "chapter-0002.md",
      expect.objectContaining({ choice_id: "stay" }),
    );
  });

  it("ignores the keys of a page that is behind the people", async () => {
    onNarrowScreen();
    details.Harbor.chapters = [chapter(1), chapter(2, { choices })];
    await open("Harbor", 2);
    click("button", "People");
    fireEvent.keyDown(document.body, { key: "1" });
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    expect(api.startChapterGeneration).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#/worlds/Harbor/2");
    fireEvent.keyDown(document.body, { key: "Escape" });
    fireEvent.keyDown(document.body, { key: "1" });
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
  });

  it("asks before another try goes to another service", async () => {
    await start();
    await act(async () =>
      FakeStream.latest.emit("error", { error: "The server stopped" }),
    );
    // In another window
    saved = { ...saved, text_provider: "gemini" };
    click("button", "Text and colors");
    await act(async () => click("radio", "Large"));
    click("button", "Try again");
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "It would now be written by Google Gemini.",
      ),
    );
    expect(FakeStream.all).toHaveLength(1);
    click("button", "Write it");
    await waitFor(() => expect(FakeStream.all).toHaveLength(2));
    // It was already asked about.
    await act(async () =>
      FakeStream.latest.emit("error", { error: "The key is wrong" }),
    );
    click("button", "Try again");
    await waitFor(() => expect(FakeStream.all).toHaveLength(3));
  });

  it("does not ask about another server at home", async () => {
    saved = { ...saved, text_provider: "local" };
    details.Harbor.chapters = [chapter(1), chapter(2, { choices })];
    await open("Harbor", 2);
    // In another window
    saved = { ...saved, local_base_url: "http://media-server:8080/v1" };
    click("button", "Run");
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
      "Harbor",
      "chapter-0002.md",
      expect.objectContaining({ services: servicesOf(saved, { no_images: false, chapter_length: "medium" }) }),
    );
  });

  it("keeps the text of a chapter that could not be saved until it is dismissed", async () => {
    await start();
    const failure = { error: "The disk is full.", unsaved: "# The Lantern" };
    await act(async () => FakeStream.latest.emit("error", failure));
    vi.mocked(api.startChapterGeneration).mockRejectedValue(new Error("No"));
    click("button", "Try again");
    await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2));
    expect(screen.getByRole("button", { name: "Copy the chapter" })).toBeEnabled();
    expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);
  });

  it("puts a choice made during the picture in line", async () => {
    await start();
    store("Harbor", chapter(3, { choices }));
    progress("image", "Drawing the scene");
    fireEvent.click(await screen.findByRole("button", { name: "Stay" }));
    expect(screen.getByText("Next chapter is waiting")).toBeInTheDocument();
    expect(api.startChapterGeneration).toHaveBeenCalledTimes(1);
    await finish(chapter(3, { choices }));
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
        "Harbor",
        expect.any(String),
        expect.objectContaining({ choice_id: "stay" }),
      ),
    );
    expect(api.startChapterGeneration).toHaveBeenCalledTimes(2);
  });

  it("writes everything that waits, as it was asked for", async () => {
    details.Forest.chapters = [chapter(1), chapter(2, { choices })];
    await start();
    act(() => go({ page: "read", slug: "Forest", chapter: 2 }));
    await screen.findByText("Text 2 of Forest.");
    click("radio", "Long");
    click("button", "Stay");
    expect(screen.getByText("Next chapter is waiting")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
    click("radio", "Short");
    act(() => go({ page: "library" }));
    const writing = await screen.findByRole("group", { name: "Writing" });
    expect(within(writing).getByText("Forest")).toBeInTheDocument();
    store("Harbor", chapter(3));
    await finish(chapter(3));
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
        "Forest",
        expect.any(String),
        expect.objectContaining({ choice_id: "stay", chapter_length: "long" }),
      ),
    );
  });

  it("stops at a failure, so that nothing that waits is lost", async () => {
    details.Forest.chapters = [chapter(1), chapter(2, { choices })];
    await start();
    act(() => go({ page: "read", slug: "Forest", chapter: 2 }));
    await screen.findByText("Text 2 of Forest.");
    click("button", "Stay");
    const error = "Chapter 3 could not be saved: No space left on device.";
    const unsaved = "# The Lantern\n\nBryn climbed.";
    await act(async () => FakeStream.latest.emit("error", { error, unsaved }));
    expect(screen.getByRole("alert")).toHaveTextContent(`Harbor: ${error}`);
    expect(screen.getByText("Next chapter is waiting")).toBeInTheDocument();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    click("button", "Copy the chapter");
    expect(await screen.findByText("Copied")).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith(unsaved);
    expect(api.startChapterGeneration).toHaveBeenCalledTimes(1);
    click("button", "Dismiss");
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
        "Forest",
        expect.any(String),
        expect.objectContaining({ choice_id: "stay" }),
      ),
    );
    expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
  });

  it("does not write for a world that was deleted", async () => {
    details.Forest.chapters = [chapter(1), chapter(2, { choices })];
    vi.mocked(api.deleteWorld).mockResolvedValue({ message: "" });
    await start();
    act(() => go({ page: "read", slug: "Forest", chapter: 2 }));
    await screen.findByText("Text 2 of Forest.");
    click("button", "Stay");
    act(() => go({ page: "library" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "More for Forest" }),
    );
    click("button", "Delete world");
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Delete world",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByText("Next chapter is waiting")).toBeNull(),
    );
    store("Harbor", chapter(3));
    await finish(chapter(3));
    expect(api.startChapterGeneration).toHaveBeenCalledTimes(1);
  });

  it("can take a waiting choice back", async () => {
    await start();
    store("Harbor", chapter(3, { choices }));
    progress("image", "Drawing the scene");
    fireEvent.click(await screen.findByRole("button", { name: "Stay" }));
    click("button", "Don't write it: Harbor");
    await finish(chapter(3, { choices }));
    expect(screen.getByRole("button", { name: "Stay" })).toBeEnabled();
    expect(api.startChapterGeneration).toHaveBeenCalledTimes(1);
  });

  it("keeps a waiting choice when the page is loaded again", async () => {
    const options = { no_images: true, chapter_length: "long" } as const;
    const request = { kind: "next", slug: "Harbor", number: 3, latest: "chapter-0002.md", options };
    sessionStorage.setItem(
      "storyworld.queue",
      JSON.stringify([
        { ...request, services: servicesOf(saved, options) },
        // From version 3.1
        { ...request, slug: "Forest" },
      ]),
    );
    worlds = [summary("Harbor", { writing: true }), summary("Forest")];
    vi.mocked(api.getCurrentChapterJob).mockResolvedValue(running(2, "image"));
    go({ page: "read", slug: "Harbor", chapter: 2 });
    render(<App />);
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    progress("image", "Drawing the scene", 2);
    await screen.findByText("Text 2 of Harbor.");
    expect(screen.getByText("Next chapter is waiting")).toBeInTheDocument();
    expect(api.startChapterGeneration).not.toHaveBeenCalled();
    await finish(chapter(2));
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenCalledWith(
        "Harbor",
        "chapter-0002.md",
        expect.objectContaining({ chapter_length: "long" }),
      ),
    );
    expect(sessionStorage.getItem("storyworld.queue")).toBe("[]");
  });

  it("doesn't offer the choices of a chapter that has its answer", async () => {
    await start();
    write("# The Lantern\n\nBryn climbed.");
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(window.location.hash).toBe("#/worlds/Harbor/3");
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    await screen.findByText("Text 2 of Harbor.");
    expect(screen.queryByRole("button", { name: "Stay" })).toBeNull();
    expect(screen.getByText("Run")).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: "1" });
    expect(screen.queryByText("Next chapter is waiting")).toBeNull();
  });

  it("catches up when the next chapter was written elsewhere", async () => {
    await start();
    store("Harbor", chapter(3, { choices }));
    act(() =>
      FakeStream.latest.emit("error", { error: "Chapter 3 is already written." }),
    );
    expect(await screen.findByText("Text 3 of Harbor.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("already written");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(screen.getByRole("button", { name: "Stay" })).toBeEnabled();
  });

  it("waits with a choice until a picture is drawn", async () => {
    saved.image_provider = "comfyui";
    details.Harbor.chapters = [
      chapter(1),
      chapter(2, { choices, image_prompt: "The pier" }),
    ];
    let drawn = () => {};
    vi.mocked(api.regenerateImage).mockReturnValue(
      new Promise((resolve) => {
        drawn = resolve;
      }),
    );
    await open("Harbor", 2);
    click("button", "More for this chapter");
    click("button", "Draw a picture");
    expect(api.regenerateImage).toHaveBeenCalledWith(
      details.Harbor,
      2,
      servicesOf(saved, withPicture),
    );
    click("button", "Stay");
    expect(screen.getByText("Next chapter is waiting")).toBeInTheDocument();
    expect(api.startChapterGeneration).not.toHaveBeenCalled();
    await act(async () => drawn());
    await waitFor(() => expect(api.startChapterGeneration).toHaveBeenCalled());
  });

  it("keeps a warning while the next chapter is written", async () => {
    await start();
    const next = chapter(3, { choices });
    store("Harbor", next);
    progress("image", "Drawing the scene");
    fireEvent.click(await screen.findByRole("button", { name: "Stay" }));
    await finish({ ...next, warning: "Its picture failed." });
    await waitFor(() => expect(FakeStream.all).toHaveLength(2));
    expect(screen.getByRole("group", { name: "Writing" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Its picture failed.");
    click("button", "Dismiss");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the warning of a chapter that was saved", async () => {
    await start();
    const next = chapter(3, { title: "The Lantern" });
    store("Harbor", next);
    await finish({ ...next, warning: "Its picture failed." });
    expect(screen.getByText("Text 3 of Harbor.")).toBeInTheDocument();
    expect(screen.getByText("The chapter is ready")).toHaveRole("status");
    expect(screen.getByRole("alert")).toHaveTextContent("Its picture failed.");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("goes back to the last chapter after a stop without text", async () => {
    await start();
    progress("text", "Planning");
    click("button", "Stop");
    expect(api.stopChapterJob).toHaveBeenCalledWith("Harbor", "job", {
      keep: false,
    });
    expect(screen.getByRole("button", { name: "Stop" })).toBeDisabled();
    act(() => FakeStream.latest.emit("stopped", {}));
    expect(await screen.findByText("Text 2 of Harbor.")).toBeInTheDocument();
    expect(screen.getByText(/Nothing was saved/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run" })).toBeEnabled();
  });

  it("can keep what is there when it is stopped", async () => {
    await start();
    progress("text", "200 words");
    write("# The Lantern\n\nBryn climbed.");
    click("button", "Stop");
    expect(api.stopChapterJob).not.toHaveBeenCalled();
    click("button", "Keep this much");
    expect(api.stopChapterJob).toHaveBeenCalledWith("Harbor", "job", {
      keep: true,
    });
  });

  it("keeps a finished text while its notes are taken", async () => {
    await start();
    write("# The Lantern\n\nBryn climbed.");
    progress("post-processing", "Updating summary and characters");
    click("button", "Stop");
    click("button", "Keep it");
    expect(api.stopChapterJob).not.toHaveBeenCalled();
    click("button", "Stop");
    click("button", "Discard");
    expect(api.stopChapterJob).toHaveBeenCalledWith("Harbor", "job", {
      keep: false,
    });
  });

  it("reports on every page and leads to the finished chapter", async () => {
    await start();
    progress("text", "200 words");
    click("link", "Library");
    expect(
      await screen.findByRole("button", { name: /Harbor.*200 words/ }),
    ).toBeInTheDocument();
    const next = chapter(3, { title: "The Lantern" });
    store("Harbor", next);
    await finish(next);
    expect(screen.getByText("The Lantern is ready.")).toBeInTheDocument();
    click("button", "Read");
    expect(await screen.findByText("Text 3 of Harbor.")).toBeInTheDocument();
  });

  it("names the world of a failure and can try the same again", async () => {
    await start();
    click("link", "Library");
    fireEvent.click(await screen.findByRole("link", { name: "Forest" }));
    await screen.findByText("Text 1 of Forest.");
    await act(async () =>
      FakeStream.latest.emit("error", { error: "The server stopped" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Harbor: The server stopped",
    );
    click("button", "Try again");
    await waitFor(() =>
      expect(api.startChapterGeneration).toHaveBeenCalledTimes(2),
    );
    expect(api.startChapterGeneration).toHaveBeenLastCalledWith(
      "Harbor",
      expect.any(String),
      expect.objectContaining({ choice_id: "run" }),
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Text 1 of Forest.")).toBeInTheDocument();
  });

  it("follows a chapter that was already being written", async () => {
    worlds = [summary("Harbor", { writing: true }), summary("Forest")];
    vi.mocked(api.getCurrentChapterJob).mockResolvedValue(running(3, "text"));
    render(<App />);
    await waitFor(() =>
      expect(FakeStream.latest?.url).toBe(
        "/api/worlds/Harbor/chapters/stream/earlier",
      ),
    );
    click("button", "More for Harbor");
    expect(screen.getByRole("button", { name: "Delete world" })).toBeDisabled();
  });

  it("shows the chapter being written when the page is loaded again", async () => {
    worlds = [summary("Forest"), summary("Harbor", { writing: true })];
    vi.mocked(api.getCurrentChapterJob).mockResolvedValue(running(3, "text"));
    go({ page: "read", slug: "Harbor", chapter: 3 });
    render(<App />);
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    write("# The Lantern\n\nBryn climbed.");
    expect(screen.getByText("Bryn climbed.")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/worlds/Harbor/3");
  });

  it("shows the first chapter while it is being written", async () => {
    worlds = [summary("Harbor", { writing: true, chapter_count: 0 })];
    details.Harbor = detail("Harbor", { chapters: [], reading: null });
    vi.mocked(api.getCurrentChapterJob).mockResolvedValue(running(1, "text"));
    go({ page: "read", slug: "Harbor" });
    render(<App />);
    await waitFor(() =>
      expect(window.location.hash).toBe("#/worlds/Harbor/1"),
    );
    write("# Low Tide\n\nThe bell rang.");
    expect(screen.getByText("The bell rang.")).toBeInTheDocument();
    expect(screen.queryByText("Write the first chapter")).toBeNull();
  });

  it("closes the field for a rewrite and gives the focus back", async () => {
    await open("Harbor", 2);
    const button = screen.getByRole("button", { name: "Rewrite" });
    for (const close of [
      () => fireEvent.keyDown(document.activeElement!, { key: "Escape" }),
      () => click("button", "Cancel"),
    ]) {
      fireEvent.click(button);
      expect(
        screen.getByRole("textbox", { name: "What should change?" }),
      ).toHaveFocus();
      close();
      expect(screen.queryByRole("textbox", { name: /change/ })).toBeNull();
      expect(button).toHaveFocus();
    }
  });

  it("rewrites the latest chapter with what should change", async () => {
    vi.mocked(api.rerollChapter).mockResolvedValue({ job_id: "again" });
    await open("Harbor", 2);
    click("button", "Rewrite");
    fireEvent.change(
      screen.getByRole("textbox", { name: "What should change?" }),
      { target: { value: "More rain" } },
    );
    vi.mocked(window.scrollTo).mockClear();
    fireEvent.click(screen.getAllByRole("button", { name: "Rewrite" })[1]);
    await waitFor(() =>
      expect(api.rerollChapter).toHaveBeenCalledWith("Harbor", "chapter-0002.md", 2, expect.objectContaining({
        no_images: false,
        chapter_length: "medium",
        change: "More rain",
      })),
    );
    expect(window.scrollTo).toHaveBeenCalledWith(
      expect.objectContaining({ top: 0 }),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    write("# Chapter 2\n\nIt poured.");
    expect(screen.getByText("It poured.")).toBeInTheDocument();
    expect(screen.queryByText("Text 2 of Harbor.")).toBeNull();
  });

  it("replaces the old text of a rewritten chapter", async () => {
    vi.mocked(api.rerollChapter).mockResolvedValue({ job_id: "again" });
    await open("Harbor", 2);
    click("button", "Rewrite");
    click("button", "Start over");
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    const next = chapter(2, { filename: "chapter-0002-new.md" });
    store("Harbor", next);
    vi.mocked(api.getChapterContent).mockResolvedValue({ content: "It poured." });
    await finish(next);
    expect(await screen.findByText("It poured.")).toBeInTheDocument();
    expect(screen.queryByText("Text 2 of Harbor.")).toBeNull();
  });
});

it("shows another version of a chapter", async () => {
  details.Harbor.chapters = [
    chapter(1),
    chapter(2, { version: 2, version_count: 2 }),
  ];
  vi.mocked(api.chooseVersion).mockImplementation(async () => {
    details.Harbor = {
      ...details.Harbor,
      chapters: [
        chapter(1),
        chapter(2, { filename: "first.md", version: 1, version_count: 2 }),
      ],
    };
    return details.Harbor.chapters[1];
  });
  await open("Harbor", 2);
  const before = details.Harbor;
  vi.mocked(api.getChapterContent).mockResolvedValue({ content: "It was dry." });
  click("button", "Earlier version");
  expect(await screen.findByText("It was dry.")).toBeInTheDocument();
  expect(api.chooseVersion).toHaveBeenCalledWith(before, 2, 1);
  expect(screen.getByText("Version 1 of 2")).toBeInTheDocument();
  await act(async () => click("button", "Later version"));
  expect(api.chooseVersion).toHaveBeenLastCalledWith(details.Harbor, 2, 2);
});

it("shows what has changed when another version is refused", async () => {
  details.Harbor.chapters = [
    chapter(1),
    chapter(2, { version: 2, version_count: 2 }),
  ];
  await open("Harbor", 2);
  vi.mocked(api.chooseVersion).mockImplementation(async () => {
    details.Harbor = {
      ...details.Harbor,
      chapters: [
        chapter(1),
        chapter(2, { filename: "third.md", version: 3, version_count: 3 }),
      ],
    };
    throw new Error("The story has changed");
  });
  vi.mocked(api.getChapterContent).mockResolvedValue({ content: "It snowed." });
  click("button", "Earlier version");
  expect(await screen.findByText("It snowed.")).toBeInTheDocument();
  expect(screen.getByText("Version 3 of 3")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("has changed");
});

it("goes back to the picture before", async () => {
  details.Harbor.chapters = [chapter(1, { has_previous_scene: true })];
  const before = details.Harbor;
  vi.mocked(api.usePreviousImage).mockImplementation(async () => {
    details.Harbor = {
      ...details.Harbor,
      chapters: [chapter(1, { has_previous_scene: true, scene: "/old.png" })],
    };
  });
  await open("Harbor");
  click("button", "More for this chapter");
  click("button", "Previous picture");
  expect(
    await screen.findByRole("button", { name: "Illustration for Chapter 1" }),
  ).toBeInTheDocument();
  expect(api.usePreviousImage).toHaveBeenCalledWith(before, 1);
});

it("shows what was changed about a world", async () => {
  vi.mocked(api.updateWorld).mockImplementation(async (slug, input) => {
    const config = { ...details[slug].config, ...input } as WorldDetail["config"];
    details[slug] = { ...details[slug], config };
    return { message: "", config };
  });
  await open("Harbor");
  const edit = async (name: string, value: string) => {
    click("button", /chapters and more/);
    click("link", "Edit world");
    fireEvent.change(await screen.findByRole("textbox", { name }), {
      target: { value },
    });
    click("button", "Save");
    await screen.findByText("Text 1 of Harbor.");
  };
  await edit("Title", "The Old Harbor");
  expect(
    screen.getByRole("button", { name: "The Old Harbor: chapters and more" }),
  ).toBeInTheDocument();
  await edit("Premise", "Boats.");
  expect(api.updateWorld).toHaveBeenLastCalledWith(
    "Harbor",
    expect.objectContaining({ title: "The Old Harbor", theme: "Boats." }),
  );
});

it("only deletes a chapter after asking", async () => {
  vi.mocked(api.deleteChapter).mockImplementation(async () => {
    details.Harbor = { ...details.Harbor, chapters: [chapter(1)] };
    return { success: true, message: "" };
  });
  await open("Harbor", 2);
  click("button", "More for this chapter");
  click("button", "Delete chapter");
  expect(api.deleteChapter).not.toHaveBeenCalled();
  const question = screen.getByRole("dialog", { name: "Delete Chapter 2?" });
  fireEvent.click(
    within(question).getByRole("button", { name: "Delete chapter" }),
  );
  expect(await screen.findByText("Text 1 of Harbor.")).toBeInTheDocument();
});

it("reports a portrait that failed and lets the writing go on", async () => {
  saved.image_provider = "comfyui";
  details.Harbor.state.characters = {
    bryn: { id: "bryn", name: "Bryn", looks: "a tall person" },
  };
  let fail = (_: Error) => {};
  vi.mocked(api.drawPortrait).mockReturnValue(
    new Promise((_, reject) => (fail = reject)),
  );
  await open("Harbor", 2);
  click("button", "People");
  click("button", "Draw portrait of Bryn");
  click("button", "Draw");
  expect(api.drawPortrait).toHaveBeenCalledWith(
    details.Harbor,
    "bryn",
    "a tall person",
    servicesOf(saved, withPicture),
  );
  expect(screen.getByText("Drawing Bryn")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Rewrite" })).toBeDisabled();
  await act(async () => fail(new Error("ComfyUI is not answering")));
  expect(screen.getByRole("alert")).toHaveTextContent(
    "ComfyUI is not answering",
  );
  expect(screen.getByRole("textbox", { name: "Looks" })).toHaveValue(
    "a tall person",
  );
  expect(screen.getByRole("button", { name: "Rewrite" })).toBeEnabled();
});

it("puts a portrait into its own world", async () => {
  saved.image_provider = "comfyui";
  const person = { id: "bryn", name: "Bryn", looks: "a tall person" };
  const finish: Record<string, () => Promise<void>> = {};
  vi.mocked(api.drawPortrait).mockImplementation(
    ({ config: { slug } }) =>
      new Promise((resolve) => {
        finish[slug] = async () => {
          const { state } = details[slug];
          const bryn = { ...person, portrait: `${slug}.png` };
          details[slug] = {
            ...details[slug],
            state: { ...state, characters: { bryn } },
          };
          resolve();
        };
      }),
  );
  const draw = async (slug: string) => {
    await screen.findByText(`Text 1 of ${slug}.`);
    click("button", "Draw portrait of Bryn");
    click("button", "Draw");
  };
  for (const slug of ["Harbor", "Forest"])
    details[slug].state.characters = { bryn: person };
  await open("Harbor");
  click("button", "People");
  await draw("Harbor");
  act(() => go({ page: "read", slug: "Forest", chapter: 1 }));
  await draw("Forest");
  await act(() => finish.Harbor());
  expect(screen.queryByRole("button", { name: "Portrait of Bryn" })).toBeNull();
  expect(screen.getByText("Drawing Bryn")).toBeInTheDocument();
  await act(() => finish.Forest());
  expect(
    await screen.findByRole("button", { name: "Portrait of Bryn" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("Drawing Bryn")).toBeNull();
});

it("goes back to the portrait before", async () => {
  saved.image_provider = "comfyui";
  const person = { id: "bryn", name: "Bryn", portrait: "2.png" };
  details.Harbor.state.characters = {
    bryn: { ...person, previous_portrait: "1.png" },
  };
  const before = details.Harbor;
  vi.mocked(api.usePreviousPortrait).mockImplementation(async () => {
    const bryn = { ...person, portrait: "1.png" };
    details.Harbor = {
      ...before,
      state: { ...before.state, characters: { bryn } },
    };
  });
  await open("Harbor");
  click("button", "People");
  await act(async () => click("button", "Previous portrait of Bryn"));
  expect(api.usePreviousPortrait).toHaveBeenCalledWith(before, "bryn");
  expect(
    screen
      .getByRole("button", { name: "Portrait of Bryn" })
      .querySelector("img")!.src,
  ).toContain("1.png");
});

describe("with another service for pictures in Settings", () => {
  const drawPicture = () => {
    click("button", "More for this chapter");
    click("button", "Draw a picture");
  };
  const question = () =>
    screen.findByRole("dialog", { name: "Draw it with OpenAI?" });
  const answer = async (dialog: HTMLElement, name: string) =>
    act(async () =>
      fireEvent.click(within(dialog).getByRole("button", { name })),
    );
  const painters = (
    request: typeof api.regenerateImage | typeof api.drawPortrait,
  ) =>
    vi
      .mocked(request)
      .mock.calls.map(
        (sent) => (sent[sent.length - 1] as Services).image_provider,
      );

  beforeEach(async () => {
    saved = { ...saved, image_provider: "comfyui" };
    details.Harbor.chapters = [
      chapter(1),
      chapter(2, { choices, image_prompt: "The pier" }),
    ];
    details.Harbor.state.characters = {
      bryn: { id: "bryn", name: "Bryn", looks: "a tall person" },
    };
    await open("Harbor", 2);
    // In another window
    saved = { ...saved, image_provider: "openai" };
  });

  it("asks before a picture goes there, and only once", async () => {
    drawPicture();
    expect(screen.getByText("Drawing the picture")).toBeInTheDocument();
    const asked = await question();
    expect(screen.queryByText("Drawing the picture")).toBeNull();
    await answer(asked, "Cancel");
    expect(painters(api.regenerateImage)).toEqual(["comfyui"]);
    drawPicture();
    await answer(await question(), "Draw it");
    expect(painters(api.regenerateImage).slice(1)).toEqual([
      "comfyui",
      "openai",
    ]);
    drawPicture();
    await waitFor(() =>
      expect(painters(api.regenerateImage).slice(3)).toEqual(["openai"]),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps new looks when their portrait isn't drawn there", async () => {
    click("button", "People");
    click("button", "Draw portrait of Bryn");
    const looks = () => screen.queryByRole("textbox", { name: "Looks" });
    fireEvent.change(looks()!, { target: { value: "a short person" } });
    click("button", "Draw");
    await answer(await question(), "Cancel");
    expect(looks()).toHaveValue("a short person");
    click("button", "Draw");
    await answer(await question(), "Draw it");
    await waitFor(() => expect(looks()).toBeNull());
    expect(painters(api.drawPortrait)).toEqual([
      "comfyui",
      "comfyui",
      "openai",
    ]);
  });

  it("still asks after another change on this page", async () => {
    click("button", "Text and colors");
    await act(async () => click("radio", "Large"));
    drawPicture();
    await answer(await question(), "Cancel");
    expect(painters(api.regenerateImage)).toEqual(["comfyui"]);
  });

  it("does not ask about one at home", async () => {
    saved = {
      ...saved,
      image_provider: "comfyui",
      comfyui_base_url: "http://attic:8188",
    };
    drawPicture();
    await waitFor(() =>
      expect(painters(api.regenerateImage)).toEqual(["comfyui", "comfyui"]),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("still asks when only the writing was agreed to", async () => {
    saved = { ...saved, text_provider: "gemini" };
    click("checkbox", "Picture");
    click("button", "Stay");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "It would now be written by Google Gemini.",
    );
    click("button", "Write it");
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    await act(async () => FakeStream.latest.emit("stopped", {}));
    drawPicture();
    await question();
  });

  it("is what the Settings page shows", async () => {
    act(() => go({ page: "settings", section: "pictures" }));
    expect(await screen.findByLabelText("OpenAI API key")).toBeInTheDocument();
  });
});

it("asks only once about another service for the chapters", async () => {
  details.Harbor.chapters = [chapter(1), chapter(2, { choices })];
  await open("Harbor", 2);
  // In another window
  saved = { ...saved, text_provider: "gemini" };
  click("button", "Stay");
  fireEvent.click(await screen.findByRole("button", { name: "Write it" }));
  await waitFor(() => expect(FakeStream.all).toHaveLength(1));
  await act(async () => FakeStream.latest.emit("stopped", {}));
  click("button", "Stay");
  await waitFor(() => expect(FakeStream.all).toHaveLength(2));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("shows a correction everywhere once it is saved", async () => {
  details.Harbor.state.characters = { bryn: { id: "bryn", name: "Bryn" } };
  details.Harbor.chapters[1].characters_in_scene = ["Bryn"];
  const change = vi
    .mocked(api.correctEntry)
    .mockImplementationOnce(async () => {
      details.Harbor = {
        ...details.Harbor,
        state: {
          ...details.Harbor.state,
          characters: { bryn: { id: "bryn", name: "Bryn", looks: "tall" } },
        },
      };
      throw new Error("The story has changed");
    })
    .mockImplementation(async () => {
      details.Harbor = {
        ...details.Harbor,
        state: {
          ...details.Harbor.state,
          characters: { bryn: { id: "bryn", name: "Brina" } },
        },
      };
    });
  await open("Harbor", 2);
  click("button", "People");
  click("button", "Edit Bryn");
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), {
    target: { value: "Brina" },
  });
  await act(async () => click("button", "Save"));
  expect(screen.getByRole("alert")).toHaveTextContent("has changed");
  expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Brina");
  // What it says now can be checked before it is saved again.
  expect(screen.getByRole("textbox", { name: "Looks" })).toHaveValue("tall");
  await act(async () => click("button", "Save"));
  expect(change).toHaveBeenLastCalledWith(
    expect.objectContaining({ chapters: details.Harbor.chapters }),
    "characters",
    "bryn",
    { name: "Brina" },
  );
  expect(screen.getByRole("heading", { name: "Brina" })).toBeInTheDocument();
});

it("gives the focus back to the menu a dialog was opened from", async () => {
  vi.mocked(api.checkExport).mockResolvedValue(undefined);
  await open("Harbor", 2);
  for (const [menu, item] of [
    ["Harbor: chapters and more", "Export"],
    ["More for this chapter", "Delete chapter"],
  ]) {
    click("button", menu);
    await act(async () => click("button", item));
    fireEvent(screen.getByRole("dialog"), new Event("cancel"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: menu })).toHaveFocus();
  }
});

describe("the library", () => {
  it("deletes a world after asking", async () => {
    vi.mocked(api.deleteWorld).mockImplementation(async () => {
      worlds = [summary("Harbor")];
      return { message: "" };
    });
    render(<App />);
    fireEvent.click(
      await screen.findByRole("button", { name: "More for Forest" }),
    );
    click("button", "Delete world");
    const question = screen.getByRole("dialog", { name: "Delete Forest?" });
    fireEvent.click(
      within(question).getByRole("button", { name: "Delete world" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Forest" })).toBeNull(),
    );
    expect(api.deleteWorld).toHaveBeenCalledWith("Forest");
  });

  it("exports a world that isn't open", async () => {
    vi.mocked(api.checkExport).mockResolvedValue(undefined);
    render(<App />);
    fireEvent.click(
      await screen.findByRole("button", { name: "More for Forest" }),
    );
    click("button", "Export");
    expect(
      await screen.findByRole("img", { name: "Cover of Forest" }),
    ).toBeInTheDocument();
  });
});

describe("searching", () => {
  const search = async (words: string) => {
    fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
    fireEvent.change(screen.getByRole("combobox", { name: /Search/ }), {
      target: { value: words },
    });
  };

  it("opens the chapter with the words", async () => {
    vi.mocked(api.search).mockResolvedValue([
      {
        kind: "text",
        slug: "Forest",
        world: "Forest",
        name: "Chapter 2",
        chapter: 2,
        passage: "Text 2 of Forest.",
      },
    ]);
    await open("Harbor");
    await search("2 of");
    fireEvent.click(await screen.findByRole("option", { name: /Chapter 2/ }));
    expect(await screen.findByText("Text 2 of Forest.")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/worlds/Forest/2?find=2%20of");
  });

  it.each([
    [1, 2, 2],
    [2, 1, 2],
    [1, null, 1],
  ])(
    "from chapter %s, shows a person who appears in chapter %s at chapter %s",
    async (from, chapter, shown) => {
      const hit = { slug: "Harbor", world: "Harbor", name: "Bryn", chapter };
      vi.mocked(api.search).mockResolvedValue([{ kind: "person", ...hit }]);
      await open("Harbor", from);
      await search("bryn");
      fireEvent.click(await screen.findByRole("option", { name: /Bryn/ }));
      expect(
        await screen.findByRole("complementary", { name: "People" }),
      ).toBeInTheDocument();
      expect(window.location.hash).toBe(`#/worlds/Harbor/${shown}`);
    },
  );

  it("asks before it leaves a half-filled form", async () => {
    vi.mocked(api.search).mockResolvedValue([]);
    go({ page: "new" });
    render(<App />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Title" }), {
      target: { value: "The Ferry" },
    });
    // Closing the page asks too.
    const closing = new Event("beforeunload", { cancelable: true });
    expect(fireEvent(window, closing)).toBe(false);
    await search("");
    fireEvent.click(screen.getByRole("option", { name: /Forest/ }));
    const question = screen.getByRole("dialog", {
      name: "Leave without saving?",
    });
    fireEvent.click(
      within(question).getByRole("button", { name: "Keep editing" }),
    );
    expect(screen.getByRole("textbox", { name: "Title" })).toHaveValue(
      "The Ferry",
    );

    await search("");
    fireEvent.click(screen.getByRole("option", { name: /Forest/ }));
    click("button", "Discard changes");
    expect(await screen.findByText("Text 1 of Forest.")).toBeInTheDocument();
  });
});

describe("a new world", () => {
  const create = async (button: string) => {
    vi.mocked(api.createWorld).mockImplementation(async (input) => {
      worlds = [summary("Ferry", { chapter_count: 0 }), ...worlds];
      details.Ferry = detail("Ferry", {
        chapters: [],
        reading: null,
        state: { next_chapter: 1, characters: {}, locations: {} },
      });
      return { ...worlds[0], title: input.title };
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "New world" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Title" }), {
      target: { value: "Ferry" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Premise" }), {
      target: { value: "A ferry with a greenhouse." },
    });
    click("button", button);
  };

  it("starts with its first chapter", async () => {
    await create("Write the first chapter");
    await waitFor(() => expect(FakeStream.all).toHaveLength(1));
    expect(api.startChapterGeneration).toHaveBeenCalledWith(
      "Ferry",
      "",
      expect.anything(),
    );
    act(() =>
      FakeStream.latest.emit("draft", {
        text: "# Low Water\n\nThe ramp dropped.",
        append: true,
      }),
    );
    expect(screen.getByText("The ramp dropped.")).toBeInTheDocument();
  });

  it("can wait", async () => {
    await create("Only create");
    expect(
      await screen.findByRole("button", { name: "Write the first chapter" }),
    ).toBeInTheDocument();
    expect(api.startChapterGeneration).not.toHaveBeenCalled();
    // Back leads to the page before the form.
    act(() => window.history.back());
    expect(
      await screen.findByRole("link", { name: "New world" }),
    ).toBeInTheDocument();
  });
});

describe("listening", () => {
  const speech = {
    name: "Kokoro",
    base_url: settings.speech_base_url,
    voices: [
      { id: "af_heart", name: "Heart", group: "American women" },
      { id: "bm_george", name: "George", group: "British men" },
    ],
  };
  const player = () => screen.findByRole("region", { name: "Narration" });
  const listen = async () => {
    await open("Harbor");
    click("button", "Listen");
    const bar = await player();
    await within(bar).findByRole("button", { name: "Pause" });
    return bar;
  };

  beforeEach(() => {
    vi.mocked(api.checkSpeech).mockResolvedValue(speech);
    vi.mocked(api.getNarration).mockResolvedValue({
      parts: [{ paragraph: 0, sentences: ["Text 1 of Harbor."] }],
    });
    vi.mocked(api.speak).mockResolvedValue({ audio: "1.mp3", starts: [0] });
  });

  it("pauses on other pages and ends in another chapter", async () => {
    await listen();
    expect(api.speak).toHaveBeenCalledWith("Harbor", "chapter-0001.md", 0);
    const audio = FakeAudio.latest;
    act(() => go({ page: "library" }));
    await waitFor(() => expect(audio.paused).toBe(true));
    act(() => go({ page: "read", slug: "Harbor", chapter: 1 }));
    fireEvent.click(
      within(await player()).getByRole("button", { name: "Play" }),
    );
    expect(audio.paused).toBe(false);
    act(() => go({ page: "read", slug: "Harbor", chapter: 2 }));
    await screen.findByText("Text 2 of Harbor.");
    expect(screen.queryByRole("region", { name: "Narration" })).toBeNull();
    await waitFor(() => expect(audio.src).toBe(""));
  });

  it("is out of reach while the people are on top of it", async () => {
    onNarrowScreen();
    await listen();
    const dock = (await player()).closest(".dock");
    expect(dock).not.toHaveAttribute("inert");
    click("button", "People");
    expect(dock).toHaveAttribute("inert");
    expect(screen.getByRole("main", { hidden: true })).toHaveAttribute("inert");
    click("button", "Close people");
    expect(dock).not.toHaveAttribute("inert");
  });

  it("can be paused from the top of the page", async () => {
    await listen();
    fireEvent.click(screen.getAllByRole("button", { name: "Pause" })[0]);
    expect(FakeAudio.latest.paused).toBe(true);
    click("button", "Listen");
    expect(FakeAudio.latest.paused).toBe(false);
  });

  it("has everything in a menu for a small screen", async () => {
    vi.mocked(api.getNarration).mockResolvedValue({
      parts: [
        { paragraph: 0, sentences: ["Text 1"] },
        { paragraph: 1, sentences: ["of Harbor."] },
      ],
    });
    vi.mocked(api.speak).mockImplementation(async (_, __, part) => ({
      audio: `part-${part}.mp3`,
      starts: [0],
    }));
    const bar = await listen();
    expect(FakeAudio.latest.src).toContain("part-0.mp3");
    fireEvent.click(
      within(bar).getByRole("button", { name: "Voice, speed and paragraphs" }),
    );
    const menu = within(document.querySelector<HTMLElement>(".menu")!);
    fireEvent.click(menu.getByRole("button", { name: "Next paragraph" }));
    await waitFor(() =>
      expect(FakeAudio.latest.src).toContain("part-1.mp3"),
    );
    fireEvent.change(menu.getByRole("combobox", { name: "Voice" }), {
      target: { value: "bm_george" },
    });
    await waitFor(() => expect(saved.speech_voice).toBe("bm_george"));
    expect(FakeAudio.latest.paused).toBe(false);
  });

  it("gives the focus back when it is closed", async () => {
    const bar = await listen();
    expect(within(bar).getByRole("button", { name: "Pause" })).toHaveFocus();
    click("button", "Stop listening");
    expect(screen.getByRole("button", { name: "Listen" })).toHaveFocus();
  });

  it("reads on with another voice", async () => {
    await listen();
    fireEvent.change(await screen.findByRole("combobox", { name: "Voice" }), {
      target: { value: "bm_george" },
    });
    await waitFor(() => expect(api.speak).toHaveBeenCalledTimes(2));
    expect(api.updateSettings).toHaveBeenCalledWith({
      speech_voice: "bm_george",
    });
    expect(screen.getByRole("combobox", { name: "Voice" })).toHaveValue(
      "bm_george",
    );
  });

  it("says why it can't play and leads to its settings", async () => {
    vi.mocked(api.speak).mockRejectedValue(new Error("No server answers."));
    await open("Harbor");
    click("button", "Listen");
    const bar = await player();
    expect(await within(bar).findByRole("alert")).toHaveTextContent(
      "No server answers.",
    );
    fireEvent.click(within(bar).getByRole("button", { name: "Settings" }));
    expect(
      await screen.findByRole("heading", { name: "Narration" }),
    ).toBeInTheDocument();
  });
});
