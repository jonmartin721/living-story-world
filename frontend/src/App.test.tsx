import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "./App";
import { api } from "./api/client";
import { useEventStream } from "./hooks/useEventStream";

vi.mock("./api/client", () => ({
  api: {
    getProviders: vi
      .fn()
      .mockResolvedValue({ text: {}, image: {}, reviewed_on: "2026-09-21" }),
    startChapterGeneration: vi.fn(),
    stopChapterJob: vi.fn(),
    selectChoice: vi.fn(),
    drawPortrait: vi.fn(),
    getCurrentChapterJob: vi.fn().mockResolvedValue(null),
    listWorlds: vi.fn(),
    getSettings: vi.fn(),
    getLocalServers: vi.fn().mockResolvedValue({ text: [], comfyui: [] }),
    updateSettings: vi.fn(),
    getWorld: vi.fn(),
    getChapterContent: vi.fn(),
    setCurrentWorld: vi.fn(),
  },
}));
vi.mock("./hooks/useEventStream", () => ({
  useEventStream: vi.fn(() => ({
    status: "idle",
    progress: null,
    draft: "",
    error: null,
  })),
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getCurrentChapterJob).mockResolvedValue(null);
  window.localStorage.clear();
  sessionStorage.clear();
  const world = (slug: string) => ({
    title: slug,
    slug,
    theme: `${slug} setting`,
    style_pack: "storybook-ink",
    text_model: "test",
    image_model: "test",
    maturity_level: "general",
    preset: "cozy-adventure",
    enable_choices: false,
    tick: 0,
    chapter_count: 1,
    is_current: slug === "Harbor",
  });
  vi.mocked(api.listWorlds).mockResolvedValue([
    world("Harbor"),
    world("Forest"),
  ]);
  vi.mocked(api.getSettings).mockResolvedValue(
    {} as Awaited<ReturnType<typeof api.getSettings>>,
  );
  vi.mocked(api.setCurrentWorld).mockResolvedValue({ message: "Selected" });
  vi.mocked(api.getWorld).mockImplementation(async (slug) => ({
    config: world(slug),
    state: { tick: 0, next_chapter: 2, characters: {}, locations: {} },
    is_current: true,
    chapters: [
      {
        number: 1,
        title: "Opening",
        filename: "chapter-0001.md",
        characters_in_scene: [],
        choices: [],
      },
    ],
  }));
  vi.mocked(api.getChapterContent).mockImplementation(async (slug) => ({
    content: `Only the ${slug} story.`,
  }));
});

it("keeps a failed initial load recoverable without showing an empty library", async () => {
  vi.mocked(api.listWorlds).mockRejectedValueOnce(new Error("Connection lost"));
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Connection lost");
  expect(
    screen.queryByRole("button", { name: "Create world" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Only the Harbor story.")).toBeInTheDocument();
});

it("rolls back reading preferences if saving fails", async () => {
  vi.mocked(api.getSettings).mockResolvedValue({
    reader_font_family: "Georgia",
    reader_font_size: "medium",
  } as Awaited<ReturnType<typeof api.getSettings>>);
  vi.mocked(api.updateSettings).mockRejectedValueOnce(
    new Error("Could not save"),
  );
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  fireEvent.click(screen.getByRole("button", { name: "Reading appearance" }));
  fireEvent.click(screen.getByRole("radio", { name: "Sans" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not save");
  expect(screen.getByRole("radio", { name: "Serif" })).toBeChecked();
});

it.each(["idle", "discovered", "restored"])(
  "keeps chapter caches isolated with a %s job",
  async (mode) => {
    sessionStorage.clear();
    vi.mocked(useEventStream).mockClear();
    if (mode === "restored")
      sessionStorage.setItem(
        "activeChapterJob",
        JSON.stringify({ slug: "Harbor", jobId: "saved-job" }),
      );
    vi.mocked(api.getCurrentChapterJob).mockResolvedValue(
      mode === "discovered"
        ? {
            job_id: "saved-job",
            status: "running",
            progress: null,
            text: "",
            chapter: null,
            error: null,
          }
        : null,
    );
    render(<App />);
    await screen.findByText("Only the Harbor story.");
    if (mode !== "idle")
      await waitFor(() =>
        expect(useEventStream).toHaveBeenCalledWith(
          "/api/worlds/Harbor/chapters/stream/saved-job",
          expect.any(Object),
        ),
      );
    fireEvent.click(screen.getByRole("button", { name: /^‹ Library$/ }));
    fireEvent.click(screen.getByRole("button", { name: /Forest.*1 chapter/ }));
    await screen.findByText("Only the Forest story.");
    expect(
      screen.queryByText("Only the Harbor story."),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^‹ Library$/ }));
    fireEvent.click(screen.getByRole("button", { name: /Harbor.*1 chapter/ }));
    await screen.findByText("Only the Harbor story.");
    await waitFor(() =>
      expect(api.getChapterContent).toHaveBeenCalledWith("Forest", 1),
    );
  },
);

it("switches all four themes and restores the selected theme after remount", async () => {
  window.localStorage.clear();
  sessionStorage.clear();
  const { unmount } = render(<App />);
  await screen.findByText("Only the Harbor story.");
  expect(document.documentElement.dataset.theme).toBe("literary");
  fireEvent.click(screen.getByRole("button", { name: "Reading appearance" }));
  for (const [name, id, scheme] of [
    ["Charcoal & sage", "sage", "dark"],
    ["Sepia & copper", "sepia", "dark"],
    ["Aubergine & rose", "rose", "dark"],
    ["Warm literary", "literary", "light"],
    ["Charcoal & sage", "sage", "dark"],
  ]) {
    fireEvent.click(screen.getByRole("radio", { name: new RegExp(name) }));
    expect(document.documentElement.dataset.theme).toBe(id);
    expect(document.documentElement.style.colorScheme).toBe(scheme);
    expect(window.localStorage.getItem("storyworld.theme")).toBe(id);
  }
  unmount();
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  expect(document.documentElement.dataset.theme).toBe("sage");
  fireEvent.click(screen.getByRole("button", { name: "Reading appearance" }));
  expect(screen.getByRole("radio", { name: /Charcoal & sage/ })).toBeChecked();
});

it("does not request the old chapter from an empty world during a background job", async () => {
  sessionStorage.setItem(
    "activeChapterJob",
    JSON.stringify({ slug: "Harbor", jobId: "saved-job" }),
  );
  const getWorld = vi.mocked(api.getWorld).getMockImplementation()!;
  vi.mocked(api.getWorld).mockImplementation(async (slug) => {
    const detail = await getWorld(slug);
    return slug === "Forest" ? { ...detail, chapters: [] } : detail;
  });
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  fireEvent.click(screen.getByRole("button", { name: /^‹ Library$/ }));
  fireEvent.click(screen.getByRole("button", { name: /Forest.*1 chapter/ }));
  await screen.findByRole("heading", { name: "Forest", level: 1 });
  expect(api.getChapterContent).not.toHaveBeenCalledWith("Forest", 1);
  expect(
    screen.getByRole("button", { name: /Writing elsewhere/ }),
  ).toBeDisabled();
  expect(
    screen.getByRole("region", { name: "Writing in Harbor" }),
  ).toBeInTheDocument();
});

it("starts the next chapter with the reader's generation options", async () => {
  vi.mocked(api.startChapterGeneration).mockResolvedValue({
    job_id: "next-job",
  });
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  fireEvent.click(screen.getByText("Story options"));
  fireEvent.change(screen.getByLabelText("Chapter length"), {
    target: { value: "short" },
  });
  fireEvent.click(screen.getByLabelText("Include an illustration"));
  fireEvent.click(screen.getByRole("button", { name: /Continue story/ }));
  await waitFor(() =>
    expect(api.startChapterGeneration).toHaveBeenCalledWith("Harbor", {
      chapter_length: "short",
      no_images: true,
    }),
  );
  expect(
    await screen.findByRole("region", { name: "Writing the next chapter" }),
  ).toBeInTheDocument();
  expect(sessionStorage.getItem("activeChapterJob")).toContain("next-job");
});

describe("a chapter being written", () => {
  const stream = (stage: "text" | "image", draft: string) =>
    vi.mocked(useEventStream).mockImplementation((path) => ({
      status: path ? "streaming" : "idle",
      progress: path
        ? { stage, percent: 40, message: "312 words", number: 2 }
        : null,
      draft: path ? draft : "",
      error: null,
    }));
  const start = async () => {
    window.scrollTo = vi.fn();
    vi.mocked(api.startChapterGeneration).mockResolvedValue({ job_id: "job" });
    render(<App />);
    await screen.findByText("Only the Harbor story.");
    fireEvent.click(screen.getByRole("button", { name: /Continue story/ }));
  };
  const finish = () => vi.mocked(useEventStream).mock.lastCall![1]!;
  afterEach(() =>
    vi.mocked(useEventStream).mockImplementation(() => ({
      status: "idle",
      progress: null,
      draft: "",
      error: null,
    })),
  );

  it("appears in the reader and leaves the saved chapters within reach", async () => {
    stream("text", "# Chapter 2: The Lantern\n\nBryn climbed the pier.");
    await start();
    expect(
      await screen.findByRole("heading", { name: "The Lantern", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText("Bryn climbed the pier.")).toBeInTheDocument();
    expect(screen.getByText("312 words")).toBeInTheDocument();
    // Sticks to the window only as a direct child of the chapter.
    expect(
      screen.getByRole("region", { name: "Writing the next chapter" }).parentElement,
    ).toHaveClass("reader");
    expect(screen.queryByText(/Continue story|min read/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Opening/ }));
    expect(screen.getByText("Only the Harbor story.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Read along" }));
    expect(screen.getByText("Bryn climbed the pier.")).toBeInTheDocument();
  });

  it("can be stopped", async () => {
    stream("text", "# The Lantern\n\nBryn climbed.");
    vi.mocked(api.stopChapterJob).mockResolvedValue({ message: "Stopping" });
    await start();
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(api.stopChapterJob).toHaveBeenCalledWith("Harbor", "job");
    expect(
      await screen.findByRole("button", { name: "Stopping..." }),
    ).toBeDisabled();
    act(() => finish().onStopped!());
    expect(await screen.findByText("Only the Harbor story.")).toBeVisible();
    expect(screen.getByText(/not saved/)).toBeInTheDocument();
  });

  it("gives way to the saved chapter and keeps its warning", async () => {
    stream("image", "# The Lantern\n\nBryn climbed.");
    await start();
    expect(
      await screen.findByRole("button", { name: "Skip illustration" }),
    ).toBeInTheDocument();
    const chapter = {
      number: 2,
      title: "The Lantern",
      filename: "chapter-0002.md",
      characters_in_scene: [],
      choices: [],
    };
    const getWorld = vi.mocked(api.getWorld).getMockImplementation()!;
    vi.mocked(api.getWorld).mockImplementation(async (slug) => {
      const detail = await getWorld(slug);
      return { ...detail, chapters: [...detail.chapters, chapter] };
    });
    vi.mocked(api.getChapterContent).mockResolvedValue({
      content: "# The Lantern\n\nBryn climbed, saved.",
    });
    await act(async () =>
      finish().onComplete!({ ...chapter, warning: "Its illustration failed." }),
    );
    expect(screen.getByText("Bryn climbed, saved.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Its illustration failed.",
    );
    expect(screen.getByRole("button", { name: /Continue story/ })).toBeEnabled();
  });

  it("shows a failure in the world it belongs to", async () => {
    stream("text", "");
    await start();
    await screen.findByText("312 words");
    fireEvent.click(screen.getByRole("button", { name: "Living Storyworld library" }));
    fireEvent.click(await screen.findByRole("button", { name: /Forest.*1 chapter/ }));
    await screen.findByText("Only the Forest story.");
    act(() => finish().onError!("The model server stopped."));
    expect(screen.getByText("Harbor: The model server stopped.")).toBeVisible();
    expect(document.querySelector(".inline-error")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Living Storyworld library" }));
    fireEvent.click(await screen.findByRole("button", { name: /Harbor.*1 chapter/ }));
    await screen.findByText("Only the Harbor story.");
    expect(document.querySelector(".inline-error")).toHaveTextContent(
      "The model server stopped.",
    );
  });

  it("does not keep the old text of a rewritten chapter it could not load", async () => {
    stream("text", "# Opening\n\nNew words.");
    await start();
    await screen.findByText("New words.");
    vi.mocked(api.getChapterContent)
      .mockRejectedValueOnce(new Error("Connection lost"))
      .mockResolvedValue({ content: "# Opening\n\nNew words, saved." });
    await act(async () =>
      finish().onComplete!({
        number: 1,
        title: "Opening",
        filename: "chapter-0001-new.md",
        characters_in_scene: [],
        choices: [],
      }),
    );
    expect(await screen.findByText("New words, saved.")).toBeInTheDocument();
    expect(screen.queryByText("Only the Harbor story.")).toBeNull();
  });
});

it("waits for a choice before continuing the story", async () => {
  const choice = (id: string, text: string) => ({ id, text, description: null });
  let selected: string | null = null;
  const getWorld = vi.mocked(api.getWorld).getMockImplementation()!;
  vi.mocked(api.getWorld).mockImplementation(async (slug) => {
    const detail = await getWorld(slug);
    return {
      ...detail,
      config: { ...detail.config, enable_choices: true },
      chapters: detail.chapters.map((chapter) => ({
        ...chapter,
        choices: [choice("stay", "Stay"), choice("run", "Run")],
        selected_choice_id: selected,
      })),
    };
  });
  vi.mocked(api.selectChoice).mockImplementation(async () => {
    selected = "run";
    return { success: true };
  });
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  expect(screen.getByRole("button", { name: /Continue story/ })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Pick for me" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /Continue story/ })).toBeEnabled(),
  );
  expect(api.selectChoice).toHaveBeenCalledWith("Harbor", 1, "auto");
  expect(screen.getByRole("radio", { name: "Run" })).toBeChecked();
});

it("keeps the theme picker usable when browser storage is unavailable", async () => {
  const read = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("Unavailable");
  });
  const save = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("Unavailable");
  });
  try {
    render(<App />);
    await screen.findByText("Only the Harbor story.");
    fireEvent.click(screen.getByRole("button", { name: "Reading appearance" }));
    fireEvent.click(screen.getByRole("radio", { name: /Sepia & copper/ }));
    expect(document.documentElement.dataset.theme).toBe("sepia");
  } finally {
    read.mockRestore();
    save.mockRestore();
  }
});

it("keeps failed settings changes and shows a persistent error", async () => {
  vi.mocked(api.updateSettings).mockRejectedValue(
    new Error("Connection unavailable"),
  );
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  fireEvent.click(screen.getByRole("button", { name: "Settings" }));
  fireEvent.click(screen.getByText(/Writing instructions/));
  fireEvent.change(
    screen.getByRole("textbox", { name: /Instructions for every world/ }),
    { target: { value: "More dialogue" } },
  );
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Connection unavailable",
  );
  expect(
    screen.getByRole("textbox", { name: /Instructions for every world/ }),
  ).toHaveValue("More dialogue");
  expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(
    screen.getByRole("dialog", { name: "Leave without saving?" }),
  ).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(
    screen.getByRole("textbox", { name: /Instructions for every world/ }),
  ).toHaveValue("More dialogue");
});

it("blocks other work while a portrait is drawn and reports a failure after Lore is closed", async () => {
  vi.mocked(api.getSettings).mockResolvedValue({
    image_provider: "comfyui",
  } as Awaited<ReturnType<typeof api.getSettings>>);
  const { config, chapters, is_current } = await api.getWorld("Harbor");
  const bryn = { id: "bryn", name: "Bryn", looks: "a tall person" };
  vi.mocked(api.getWorld).mockResolvedValue({
    config,
    chapters,
    is_current,
    state: {
      tick: 0,
      next_chapter: 2,
      characters: { bryn },
      locations: {},
    },
  });
  let fail = (_: Error) => {};
  vi.mocked(api.drawPortrait).mockReturnValue(
    new Promise((_, reject) => (fail = reject)),
  );
  render(<App />);
  await screen.findByText("Only the Harbor story.");
  const lore = screen.getByRole("button", { name: "Open lore" });
  fireEvent.click(lore);
  fireEvent.click(
    screen.getByRole("button", { name: "Draw portrait of Bryn" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Draw portrait" }));
  expect(api.drawPortrait).toHaveBeenCalledWith(
    "Harbor",
    "bryn",
    "a tall person",
  );
  expect(screen.getByRole("button", { name: /Working/ })).toBeDisabled();
  fireEvent.click(lore);
  expect(screen.queryByText("Bryn")).not.toBeInTheDocument();
  await act(async () => fail(new Error("ComfyUI is not answering")));
  expect(screen.getByText("ComfyUI is not answering")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Continue story/ })).toBeEnabled();
});
