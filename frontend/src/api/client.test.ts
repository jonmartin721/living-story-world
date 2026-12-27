import { chapter, detail } from "../testing/samples";
import { api } from "./client";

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
        { into: "bryn", changes: { shown: {} } },
      ],
      [
        "/api/worlds/harbor/chapters/1/summary?latest=chapter-0002.md",
        { summary: "Rain.", shown: "Sun." },
      ],
      ["/api/worlds/harbor/chapters/2?latest=chapter-0002.md", undefined],
      ["/api/worlds/harbor/locations/mill?latest=", undefined],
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
