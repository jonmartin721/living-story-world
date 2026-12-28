import type {
  ChapterJobStatus,
  ChapterOptions,
  ChapterSummary,
  Correction,
  DamagedWorld,
  EntryKind,
  LocalServer,
  LocalServers,
  NarrationPart,
  ProviderCatalog,
  RandomWorldResponse,
  Sample,
  SearchHit,
  Services,
  SettingsResponse,
  SettingsUpdateRequest,
  SpeechServer,
  SpokenPart,
  WorldChanges,
  WorldDetail,
  WorldInput,
  WorldSummary,
} from "./types";
import { latestOf } from "../shared/latest";
import { ServicesChanged } from "./errors";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  } catch {
    throw new Error(
      "Could not reach the app. Check the connection and try again.",
    );
  }

  if (!response.ok) {
    let detail = response.statusText;
    let services: Partial<Services> | undefined;
    try {
      const payload = (await response.json()) as {
        detail?:
          string | { error?: string; services?: Partial<Services> } | unknown[];
      };
      if (typeof payload.detail === "string") detail = payload.detail;
      else if (payload.detail && !Array.isArray(payload.detail)) {
        detail = payload.detail.error ?? detail;
        services = payload.detail.services;
      } else if (Array.isArray(payload.detail))
        detail = "Please check the form values and try again.";
    } catch {
      // The response body has already been consumed by json(). Keep the status message.
    }
    if (services) throw new ServicesChanged(detail, services);
    throw new Error(detail || "Request failed");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

/** With the latest chapter on the page, so that an old page can't undo what a newer one has brought. */
const since = (latest = "") => `?latest=${encodeURIComponent(latest)}`;
const ofPage = (world: WorldDetail, path: string) =>
  `/api/worlds/${world.config.slug}/${path}${since(latestOf(world))}`;

/** What the page has in some fields, so that it can't undo a change from another page. */
function shown(
  world: WorldDetail,
  kind: EntryKind,
  id: string,
  fields: string[] = [
    "name",
    "description",
    "looks",
    "status",
    "other_names",
  ],
) {
  const entry = new Map<string, unknown>(
    Object.entries(world.state[kind][id]),
  );
  return Object.fromEntries(
    fields.map((field) => [field, entry.get(field) ?? null]),
  );
}

const pictureOf = (world: WorldDetail, chapterNumber: number) =>
  world.chapters.find(({ number }) => number === chapterNumber)?.scene ?? "";
const portraitOf = (world: WorldDetail, id: string) =>
  shown(world, "characters", id, ["looks", "portrait"]);

/** The address of a short recording in one voice. */
export const voiceSample = (voice: string) =>
  `/api/settings/speech/sample?voice=${encodeURIComponent(voice)}`;

export const api = {
  listWorlds: () => request<(WorldSummary | DamagedWorld)[]>("/api/worlds"),
  getWorld: (slug: string) => request<WorldDetail>(`/api/worlds/${slug}`),
  getSample: () => request<Sample>("/api/sample"),
  /** Adds the sample to the library. */
  openSample: () => request<{ slug: string }>("/api/sample", { method: "POST" }),
  createWorld: (input: WorldInput) =>
    request<WorldSummary>("/api/worlds", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateWorld: (slug: string, input: Partial<WorldChanges>) =>
    request<{ message: string; config: WorldDetail["config"] }>(
      `/api/worlds/${slug}`,
      {
        method: "PUT",
        body: JSON.stringify(input),
      },
    ),
  deleteWorld: (slug: string) =>
    request<{ message: string }>(`/api/worlds/${slug}`, { method: "DELETE" }),
  search: (wanted: string) =>
    request<SearchHit[]>(`/api/search?q=${encodeURIComponent(wanted)}`),
  saveReading: (slug: string, chapter: number, place: number) =>
    request<void>(`/api/worlds/${slug}/reading`, {
      method: "PUT",
      body: JSON.stringify({ chapter, place }),
      // Also arrives when the page is being closed.
      keepalive: true,
    }),
  getSettings: () => request<SettingsResponse>("/api/settings"),
  getProviders: () => request<ProviderCatalog>("/api/settings/providers"),
  checkComfyUI: (base_url: string) =>
    request<{ message: string; missing: string[] }>("/api/settings/comfyui", {
      method: "POST",
      body: JSON.stringify({ provider: "comfyui", base_url }),
    }),
  checkLocalModels: (provider: string, base_url: string) =>
    request<LocalServer>("/api/settings/local-models", {
      method: "POST",
      body: JSON.stringify({ provider, base_url }),
    }),
  checkSpeech: (base_url: string) =>
    request<SpeechServer>("/api/settings/speech", {
      method: "POST",
      body: JSON.stringify({ provider: "speech", base_url }),
    }),
  getLocalServers: () => request<LocalServers>("/api/settings/local-servers"),
  updateSettings: (input: SettingsUpdateRequest) =>
    request<{ message: string }>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(input),
    }),
  clearKeys: () =>
    request<{ message: string }>("/api/settings/clear-keys", {
      method: "POST",
    }),
  getRandomWorld: (audience: string) =>
    request<RandomWorldResponse>("/api/generate/world", {
      method: "POST",
      body: JSON.stringify({ maturity_level: audience }),
    }),
  getChapterContent: (slug: string, chapterNumber: number) =>
    request<{ content: string }>(
      `/api/worlds/${slug}/chapters/${chapterNumber}/content`,
    ),
  getNarration: (slug: string, filename: string) =>
    request<{ parts: NarrationPart[] }>(
      `/api/worlds/${slug}/narration/${filename}`,
    ),
  speak: (slug: string, filename: string, part: number) =>
    request<SpokenPart>(`/api/worlds/${slug}/narration/${filename}/${part}`, {
      method: "POST",
    }),
  getCurrentChapterJob: (slug: string) =>
    request<ChapterJobStatus | null>(
      `/api/worlds/${slug}/chapters/jobs/current`,
    ),
  stopChapterJob: (
    slug: string,
    jobId: string,
    what: { keep: boolean } | { picture: true },
  ) =>
    request<{ message: string }>(
      `/api/worlds/${slug}/chapters/jobs/${jobId}/stop`,
      { method: "POST", body: JSON.stringify(what) },
    ),
  startChapterGeneration: (
    slug: string,
    latest: string,
    input: ChapterOptions & {
      services?: Services;
      choice_id?: string;
      own_choice?: string;
    },
  ) =>
    request<{ job_id: string }>(
      `/api/worlds/${slug}/chapters${since(latest)}`,
      { method: "POST", body: JSON.stringify(input) },
    ),
  rerollChapter: (
    slug: string,
    latest: string,
    chapterNumber: number,
    input: ChapterOptions & { services?: Services; change?: string },
  ) =>
    request<{ job_id: string }>(
      `/api/worlds/${slug}/chapters/${chapterNumber}/reroll${since(latest)}`,
      { method: "PUT", body: JSON.stringify(input) },
    ),
  chooseVersion: (world: WorldDetail, chapterNumber: number, version: number) =>
    request<ChapterSummary>(ofPage(world, `chapters/${chapterNumber}/version`), {
      method: "PUT",
      body: JSON.stringify({ version }),
    }),
  regenerateImage: (
    world: WorldDetail,
    chapterNumber: number,
    services: Services,
  ) =>
    request<void>(ofPage(world, "images"), {
      method: "POST",
      body: JSON.stringify({
        chapter: chapterNumber,
        shown: pictureOf(world, chapterNumber),
        services,
      }),
    }),
  usePreviousImage: (world: WorldDetail, chapterNumber: number) =>
    request<void>(ofPage(world, `images/${chapterNumber}/previous`), {
      method: "PUT",
      body: JSON.stringify({ shown: pictureOf(world, chapterNumber) }),
    }),
  checkExport: (slug: string) => request<void>(`/api/worlds/${slug}/export`),
  drawPortrait: (
    world: WorldDetail,
    id: string,
    looks: string,
    services: Services,
  ) =>
    request<void>(ofPage(world, `portraits/${encodeURIComponent(id)}`), {
      method: "POST",
      body: JSON.stringify({ looks, shown: portraitOf(world, id), services }),
    }),
  usePreviousPortrait: (world: WorldDetail, id: string) =>
    request<void>(ofPage(world, `portraits/${encodeURIComponent(id)}`), {
      method: "PUT",
      body: JSON.stringify({ shown: portraitOf(world, id) }),
    }),
  correctEntry: (
    world: WorldDetail,
    kind: EntryKind,
    id: string,
    changes: Correction,
  ) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}`), {
      method: "PUT",
      body: JSON.stringify({
        ...changes,
        shown: shown(world, kind, id, Object.keys(changes)),
      }),
    }),
  joinEntries: (
    world: WorldDetail,
    kind: EntryKind,
    id: string,
    into: string,
    changes: Correction,
  ) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}/join`), {
      method: "POST",
      body: JSON.stringify({
        into,
        into_shown: shown(world, kind, into),
        changes: { ...changes, shown: shown(world, kind, id) },
      }),
    }),
  forgetEntry: (world: WorldDetail, kind: EntryKind, id: string) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}`), {
      method: "DELETE",
      body: JSON.stringify(shown(world, kind, id)),
    }),
  correctSummary: (world: WorldDetail, chapterNumber: number, summary: string) =>
    request<void>(ofPage(world, `chapters/${chapterNumber}/summary`), {
      method: "PUT",
      body: JSON.stringify({
        summary,
        shown:
          world.chapters.find(({ number }) => number === chapterNumber)
            ?.summary ?? "",
      }),
    }),
  deleteChapter: (world: WorldDetail, chapterNumber: number) =>
    request<{ success: boolean; message: string }>(
      ofPage(world, `chapters/${chapterNumber}`),
      { method: "DELETE" },
    ),
};
