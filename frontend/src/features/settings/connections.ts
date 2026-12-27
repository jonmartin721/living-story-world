import type { SettingsResponse, SettingsUpdateRequest } from "../../api/types";

export type Connection = {
  id: string;
  name: string;
  key: Extract<keyof SettingsUpdateRequest, `${string}_api_key`>;
  status: Extract<keyof SettingsResponse, `has_${string}`>;
};

export const connections: Connection[] = [
  {
    id: "openai",
    name: "OpenAI",
    key: "openai_api_key",
    status: "has_openai_key",
  },
  {
    id: "gemini",
    name: "Google Gemini",
    key: "gemini_api_key",
    status: "has_gemini_key",
  },
  {
    id: "openrouter",
    name: "OpenRouter",
    key: "openrouter_api_key",
    status: "has_openrouter_key",
  },
  {
    id: "horde",
    name: "AI Horde",
    key: "horde_api_key",
    status: "has_horde_key",
  },
  {
    id: "local",
    name: "Local server",
    key: "local_api_key",
    status: "has_local_key",
  },
];

export const connectionOf = (provider: string) =>
  connections.find(({ id }) => id === provider);

export function hasProviderKey(settings: SettingsResponse, provider: string) {
  const connection = connectionOf(provider);
  return !!connection && !!settings[connection.status];
}

/** Where Ollama answers, unless someone chose another address. */
export const OLLAMA_ADDRESS = "http://127.0.0.1:11434/v1";

/** The setting with the address of a model server. */
export const addressKey = (provider: string) =>
  provider === "ollama" ? "ollama_base_url" : "local_base_url";
