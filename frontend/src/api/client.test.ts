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
      api.startChapterGeneration("world", {
        after: 0,
        no_images: true,
        chapter_length: "short",
      }),
    ).rejects.toThrow("A chapter is already running.");
  });

  it("says which chapter was the latest when something is corrected", async () => {
    const send = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(null, { status: 204 }));
    const world = detail("harbor");
    world.chapters = [chapter(1), chapter(2, { version: 3 })];
    await api.joinEntries(world, "characters", "mara/vell", "bryn");
    await api.correctSummary(world, 1, "Rain.");
    world.chapters = [];
    await api.forgetEntry(world, "locations", "mill");
    expect(send.mock.calls.map(([address]) => address)).toEqual([
      "/api/worlds/harbor/characters/mara%2Fvell/join?latest=2&version=3",
      "/api/worlds/harbor/chapters/1/summary?latest=2&version=3",
      "/api/worlds/harbor/locations/mill?latest=0&version=1",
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
