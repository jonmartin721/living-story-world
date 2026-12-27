import type {
  ChapterSummary,
  SettingsResponse,
  WorldDetail,
  WorldSummary,
} from "../api/types";

export const colors = {
  dark: ["#111", "#222", "#333", "#eee", "#aaa", "#fc0", "#000", "#888"],
  light: ["#fff", "#eee", "#ccc", "#111", "#555", "#940", "#fff", "#777"],
  prefers: "dark" as const,
};

export const settings: SettingsResponse = {
  text_provider: "ollama",
  image_provider: "none",
  ollama_base_url: "http://127.0.0.1:11434/v1",
  local_base_url: "http://127.0.0.1:1234/v1",
  comfyui_base_url: "http://127.0.0.1:8188",
  local_context_tokens: 0,
  default_text_model: "",
  default_image_model: "",
  default_style_pack: "storybook-ink",
  default_preset: "cozy-adventure",
  reader_font_family: "literata",
  reader_font_size: "medium",
  reader_colors: "pictures",
  speech_base_url: "http://127.0.0.1:8880/v1",
  speech_voice: "",
  has_openai_key: false,
  has_openrouter_key: false,
  has_gemini_key: false,
  key_variables: {},
  worlds_folder: "C:\\Stories\\worlds",
};

export const chapter = (
  number: number,
  changes: Partial<ChapterSummary> = {},
): ChapterSummary => ({
  number,
  title: `Chapter ${number}`,
  filename: `chapter-000${number}.md`,
  characters_in_scene: [],
  choices: [],
  ...changes,
});

export const summary = (
  slug: string,
  changes: Partial<WorldSummary> = {},
): WorldSummary => ({
  title: slug,
  slug,
  theme: `Life in ${slug}.`,
  style_pack: "storybook-ink",
  text_model: "",
  image_model: "",
  maturity_level: "general",
  preset: "cozy-adventure",
  enable_choices: true,
  chapter_count: 2,
  colors,
  new_chapter: false,
  writing: false,
  ...changes,
});

export const detail = (
  slug: string,
  changes: Partial<WorldDetail> = {},
): WorldDetail => ({
  config: summary(slug),
  state: { next_chapter: 3, characters: {}, locations: {} },
  chapters: [chapter(1), chapter(2)],
  colors,
  reading: { chapter: 1, place: 0.4 },
  ...changes,
});
