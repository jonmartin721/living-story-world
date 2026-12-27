import type {
  ChapterJobStatus,
  ChapterOptions,
  ChapterSummary,
  Character,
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
  SettingsResponse,
  SettingsUpdateRequest,
  SpeechServer,
  SpokenPart,
  WorldDetail,
  WorldInput,
  WorldSummary,
} from "./types";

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
    try {
      const payload = (await response.json()) as {
        detail?: string | { error?: string } | unknown[];
      };
      if (typeof payload.detail === "string") detail = payload.detail;
      else if (payload.detail && !Array.isArray(payload.detail))
        detail = payload.detail.error ?? detail;
      else if (Array.isArray(payload.detail))
        detail = "Please check the form values and try again.";
    } catch {
      // The response body has already been consumed by json(). Keep the status message.
    }
    throw new Error(detail || "Request failed");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

/** With the latest chapter on the page, so that an old page can't undo what a newer one has brought. */
function ofPage({ config, chapters }: WorldDetail, path: string) {
  const { number = 0, version = 1 } = chapters[chapters.length - 1] ?? {};
  return `/api/worlds/${config.slug}/${path}?latest=${number}&version=${version}`;
}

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
  updateWorld: (slug: string, input: Partial<WorldInput>) =>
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
    request<RandomWorldResponse>(
      `/api/generate/world?maturity_level=${encodeURIComponent(audience)}`,
    ),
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
  stopChapterJob: (slug: string, jobId: string, keep = false) =>
    request<{ message: string }>(
      `/api/worlds/${slug}/chapters/jobs/${jobId}/stop`,
      { method: "POST", body: JSON.stringify({ keep }) },
    ),
  startChapterGeneration: (
    slug: string,
    input: ChapterOptions & {
      after: number;
      choice_id?: string;
      own_choice?: string;
    },
  ) =>
    request<{ job_id: string }>(`/api/worlds/${slug}/chapters`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  rerollChapter: (
    slug: string,
    chapterNumber: number,
    input: ChapterOptions & { change?: string },
  ) =>
    request<{ job_id: string }>(
      `/api/worlds/${slug}/chapters/${chapterNumber}/reroll`,
      {
        method: "PUT",
        body: JSON.stringify(input),
      },
    ),
  chooseVersion: (slug: string, chapterNumber: number, version: number) =>
    request<ChapterSummary>(
      `/api/worlds/${slug}/chapters/${chapterNumber}/version`,
      { method: "PUT", body: JSON.stringify({ version }) },
    ),
  regenerateImage: (slug: string, chapterNumber: number) =>
    request<{ scene: string; chapter: number }>(`/api/worlds/${slug}/images`, {
      method: "POST",
      body: JSON.stringify({ chapter: chapterNumber }),
    }),
  usePreviousImage: (slug: string, chapterNumber: number) =>
    request<{ scene: string; chapter: number }>(
      `/api/worlds/${slug}/images/${chapterNumber}/previous`,
      { method: "PUT" },
    ),
  checkExport: (slug: string) => request<void>(`/api/worlds/${slug}/export`),
  drawPortrait: (slug: string, characterId: string, looks: string) =>
    request<Character>(
      `/api/worlds/${slug}/characters/${encodeURIComponent(characterId)}/portrait`,
      { method: "POST", body: JSON.stringify({ looks }) },
    ),
  usePreviousPortrait: (slug: string, characterId: string) =>
    request<Character>(
      `/api/worlds/${slug}/characters/${encodeURIComponent(characterId)}/portrait/previous`,
      { method: "PUT" },
    ),
  correctEntry: (
    world: WorldDetail,
    kind: EntryKind,
    id: string,
    changes: Correction,
  ) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}`), {
      method: "PUT",
      body: JSON.stringify(changes),
    }),
  joinEntries: (world: WorldDetail, kind: EntryKind, id: string, into: string) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}/join`), {
      method: "POST",
      body: JSON.stringify({ into }),
    }),
  forgetEntry: (world: WorldDetail, kind: EntryKind, id: string) =>
    request<void>(ofPage(world, `${kind}/${encodeURIComponent(id)}`), {
      method: "DELETE",
    }),
  correctSummary: (world: WorldDetail, chapterNumber: number, summary: string) =>
    request<void>(ofPage(world, `chapters/${chapterNumber}/summary`), {
      method: "PUT",
      body: JSON.stringify({ summary }),
    }),
  deleteChapter: (slug: string, chapterNumber: number) =>
    request<{ success: boolean; message: string }>(
      `/api/worlds/${slug}/chapters/${chapterNumber}`,
      { method: "DELETE" },
    ),
};
