export type Choice = {
  id: string;
  text: string;
  description?: string | null;
};

/** ground, raised, edge, ink, soft, glow and the text color on glow. */
export type Palette = {
  dark: string[];
  light: string[];
  prefers: "dark" | "light";
};

export type ChapterSummary = {
  number: number;
  title: string;
  filename: string;
  summary?: string | null;
  scene_prompt?: string | null;
  image_prompt?: string | null;
  characters_in_scene: string[];
  choices: Choice[];
  selected_choice_id?: string | null;
  /** What the reader wrote instead of picking a choice. */
  own_choice?: string | null;
  version?: number;
  version_count?: number;
  has_previous_scene?: boolean;
  words?: number;
  generated_at?: string | null;
  text_model_used?: string | null;
  image_model_used?: string | null;
  scene?: string | null;
};

export type WorldSummary = {
  title: string;
  slug: string;
  theme: string;
  style_pack: string;
  text_model: string;
  image_model: string;
  maturity_level: string;
  preset: string;
  enable_choices: boolean;
  chapter_count: number;
  cover?: string | null;
  colors: Palette;
  last_read?: string | null;
  /** The chapter to go on with, and the minutes left in it. */
  resume?: { chapter: number; title: string; minutes: number } | null;
  new_chapter: boolean;
  writing: boolean;
  memory?: string | null;
  authors_note?: string | null;
  world_instructions?: string | null;
};

/** A world whose files can't be read. */
export type DamagedWorld = { title: string; folder: string; problem: string };

export type WorldConfig = {
  title: string;
  slug: string;
  theme: string;
  style_pack: string;
  text_model: string;
  image_model: string;
  text_model_providers?: string[];
  image_model_providers?: string[];
  maturity_level: string;
  preset: string;
  enable_choices: boolean;
  memory?: string | null;
  authors_note?: string | null;
  world_instructions?: string | null;
};

export type Character = {
  id: string;
  name: string;
  description?: string | null;
  looks?: string | null;
  portrait?: string | null;
  previous_portrait?: string | null;
  status?: string | null;
  /** The number of the last chapter they were in. */
  last_seen?: number | null;
  /** What they are called in what was written before the name was changed. */
  other_names?: string[];
};

export type Place = {
  id: string;
  name: string;
  description?: string | null;
  other_names?: string[];
};

/** What the story keeps notes on. */
export type EntryKind = "characters" | "locations";

export type Correction = {
  name?: string;
  description?: string;
  looks?: string;
  status?: string;
};

export type WorldDetail = {
  config: WorldConfig;
  state: {
    next_chapter: number;
    characters: Record<string, Character>;
    locations: Record<string, Place>;
  };
  chapters: ChapterSummary[];
  colors: Palette;
  /** The chapter to go on with, and how much of it is read, from 0 to 1. */
  reading: { chapter: number; place: number } | null;
};

export type WorldInput = {
  title: string;
  theme: string;
  style_pack: string;
  maturity_level: string;
  preset: string;
  enable_choices: boolean;
  memory?: string;
  authors_note?: string;
  world_instructions?: string;
};

/** A new world always starts with the models from Settings. */
export type WorldChanges = WorldInput & {
  text_model?: string;
  image_model?: string;
};

export type SettingsResponse = {
  text_provider: string;
  image_provider: string;
  has_openai_key: boolean;
  has_openrouter_key: boolean;
  has_gemini_key: boolean;
  has_local_key?: boolean;
  has_horde_key?: boolean;
  /** The environment variable of each service whose key comes from one. */
  key_variables: Record<string, string>;
  speech_base_url: string;
  speech_voice: string;
  comfyui_base_url: string;
  comfyui_workflow?: string;
  comfyui_prompt_node?: string;
  local_reasoning_effort?: string;
  local_context_tokens?: number;
  ollama_base_url: string;
  local_base_url: string;
  global_instructions?: string | null;
  default_style_pack: string;
  default_preset: string;
  default_text_model: string;
  default_image_model: string;
  reader_font_family: string;
  reader_font_size: string;
  reader_colors: string;
  worlds_folder: string;
};

export type SettingsUpdateRequest = {
  text_provider?: string;
  image_provider?: string;
  openai_api_key?: string;
  openrouter_api_key?: string;
  gemini_api_key?: string;
  local_api_key?: string;
  horde_api_key?: string;
  speech_base_url?: string;
  speech_voice?: string;
  comfyui_base_url?: string;
  comfyui_workflow?: string;
  comfyui_prompt_node?: string;
  local_reasoning_effort?: string;
  local_context_tokens?: number;
  ollama_base_url?: string;
  local_base_url?: string;
  global_instructions?: string;
  default_style_pack?: string;
  default_preset?: string;
  default_text_model?: string;
  default_image_model?: string;
  reader_font_family?: string;
  reader_font_size?: string;
  reader_colors?: string;
};

export type ProviderOption = {
  billing?: "local" | "free_tier" | "free" | "disabled" | "paid";
  name: string;
  url: string;
  models: {
    id: string;
    name: string;
    note: string;
    input_price: number | null;
    output_price: number | null;
  }[];
};
export type ProviderCatalog = {
  text: Record<string, ProviderOption>;
  image: Record<string, ProviderOption>;
  reviewed_on: string;
};

export type LocalServer = {
  provider: string;
  name: string;
  base_url: string;
  models: {
    id: string;
    /** The most the server gives this model. Null when it does not say. */
    context_tokens: number | null;
    automatic_tokens: number;
    loaded: boolean;
  }[];
};
export type Voice = { id: string; name: string; group: string };
export type SpeechServer = { name: string; base_url: string; voices: Voice[] };
export type LocalServers = {
  text: LocalServer[];
  comfyui: string[];
  speech: SpeechServer[];
};

export type NarrationPart = { paragraph: number; sentences: string[] };
export type SpokenPart = {
  audio: string;
  /** The second each sentence starts at. Null when the server does not say. */
  starts: number[] | null;
};

export type RandomWorldResponse = {
  title: string;
  theme: string;
  style_pack: string;
  preset: string;
  memory: string;
  is_sample?: boolean;
};

export type ChapterOptions = {
  no_images: boolean;
  chapter_length: "short" | "medium" | "long";
};

/** What writes and illustrates a chapter. The addresses are those of the reader's own servers. */
export type Services = {
  text_provider: string;
  text_address: string;
  image_provider: string;
  image_address: string;
};

export type SearchHit = {
  kind: "world" | "chapter" | "person" | "place" | "text";
  slug: string;
  world: string;
  name: string;
  /** Of a person or place. */
  id?: string | null;
  /** For a person, the first one they are in. */
  chapter?: number | null;
  picture?: string | null;
  passage?: string | null;
};

export type JobProgress = {
  stage:
    | "init"
    | "text"
    | "post-processing"
    | "saving"
    | "image"
    | "complete"
    | "error";
  percent: number;
  message: string;
  /** The chapter being written. */
  number?: number | null;
};

/** A saved chapter, with a warning when a later step such as its illustration failed. */
export type FinishedChapter = ChapterSummary & { warning?: string };

/** A finished story that comes with the app. */
export type Sample = { picture: string; colors: Palette };

export type ChapterJobStatus = {
  job_id: string;
  status: "running" | "complete" | "error" | "stopped";
  progress: JobProgress | null;
  text: string;
  chapter: FinishedChapter | null;
  error: string | null;
  /** The text of a chapter that could not be saved. */
  unsaved: string | null;
};
