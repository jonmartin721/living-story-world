import { chapter, detail } from "../testing/samples";
import { api } from "./client";
import { ServicesChanged } from "./errors";

describe("api client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the conflict message from a running world operation", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: { error: "A chapter is already running.", job_id: "job" },
        }),
        { status: 409 },
      ),
    );
    await expect(
      api.startChapterGeneration("world", "", {
        no_images: true,
        chapter_length: "short",
      }),
    ).rejects.toThrow("A chapter is already running.");
  });

  it("passes on which services Settings has now", async () => {
    const services = {
      text_provider: "gemini",
      text_address: "",
      image_provider: "none",
      image_address: "",
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ detail: { error: "Settings changed.", services } }),
        { status: 409 },
      ),
    );
    const refused = api.rerollChapter("harbor", "chapter-0001.md", 1, {
      no_images: true,
      chapter_length: "short",
    });
    await expect(refused).rejects.toBeInstanceOf(ServicesChanged);
    await expect(refused).rejects.toMatchObject({
      message: "Settings changed.",
      services,
    });
  });

  it("says what the page shows when something is corrected", async () => {
    const send = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(null, { status: 204 }));
    const world = detail("harbor");
    world.chapters = [chapter(1, { summary: "Sun." }), chapter(2)];
    world.state.characters["mara/vell"] = {
      id: "mara/vell",
      name: "Mara",
      looks: "tall",
    };
    world.state.characters.bryn = {
      id: "bryn",
      name: "Bryn",
      other_names: ["Olin"],
    };
    world.state.locations.mill = { id: "mill", name: "The Mill" };
    const nothing = {
      description: null,
      looks: null,
      status: null,
      other_names: null,
    };
    const changes = { looks: "short", status: "at sea" };
    await api.correctEntry(world, "characters", "mara/vell", changes);
    await api.joinEntries(world, "characters", "mara/vell", "bryn", {});
    await api.correctSummary(world, 1, "Rain.");
    await api.deleteChapter(world, 2);
    world.chapters = [];
    await api.forgetEntry(world, "locations", "mill");
    const sent = send.mock.calls.map(([address, init]) => [
      address,
      init?.body ? JSON.parse(init.body as string) : undefined,
    ]);
    const mara = "/api/worlds/harbor/characters/mara%2Fvell";
    expect(sent).toEqual([
      [
        `${mara}?latest=chapter-0002.md`,
        { ...changes, shown: { looks: "tall", status: null } },
      ],
      [
        `${mara}/join?latest=chapter-0002.md`,
        {
          into: "bryn",
          into_shown: { ...nothing, name: "Bryn", other_names: ["Olin"] },
          changes: { shown: { ...nothing, name: "Mara", looks: "tall" } },
        },
      ],
      [
        "/api/worlds/harbor/chapters/1/summary?latest=chapter-0002.md",
        { summary: "Rain.", shown: "Sun." },
      ],
      ["/api/worlds/harbor/chapters/2?latest=chapter-0002.md", undefined],
      [
        "/api/worlds/harbor/locations/mill?latest=",
        { ...nothing, name: "The Mill" },
      ],
    ]);
  });

  it("says which picture the page shows when it gets another one", async () => {
    const send = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response("{}"));
    const world = detail("harbor");
    world.chapters = [
      chapter(1, { scene: "/worlds/harbor/1.png" }),
      chapter(2),
    ];
    world.state.characters.bryn = {
      id: "bryn",
      name: "Bryn",
      looks: "tall",
      portrait: "1.png",
    };
    world.state.characters.olin = { id: "olin", name: "Olin" };
    const services = {
      text_provider: "local",
      text_address: "",
      image_provider: "openai",
      image_address: "",
    };
    await api.regenerateImage(world, 1, services);
    await api.usePreviousImage(world, 2);
    await api.drawPortrait(world, "bryn", "short", services);
    await api.usePreviousPortrait(world, "olin");
    const sent = send.mock.calls.map(([address, init]) => [
      address,
      JSON.parse(init!.body as string),
    ]);
    const latest = "?latest=chapter-0002.md";
    const of = "/api/worlds/harbor";
    expect(sent).toEqual([
      [
        `${of}/images${latest}`,
        { chapter: 1, shown: "/worlds/harbor/1.png", services },
      ],
      [`${of}/images/2/previous${latest}`, { shown: "" }],
      [
        `${of}/portraits/bryn${latest}`,
        {
          looks: "short",
          shown: { looks: "tall", portrait: "1.png" },
          services,
        },
      ],
      [
        `${of}/portraits/olin${latest}`,
        { shown: { looks: null, portrait: null } },
      ],
    ]);
  });

  it("handles a non-JSON error response without reading its body twice", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("Unavailable", {
        status: 503,
        statusText: "Service unavailable",
      }),
    );
    await expect(api.listWorlds()).rejects.toThrow("Service unavailable");
  });

  it("explains connection failures without exposing the browser's fetch error", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(
      new TypeError("Failed to fetch"),
    );
    await expect(
      api.updateSettings({ reader_font_size: "large" }),
    ).rejects.toThrow(
      "Could not reach the app. Check the connection and try again.",
    );
  });
});
