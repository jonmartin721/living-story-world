import type { SettingsResponse, SettingsUpdateRequest } from "../../api/types";

export const connections: {
  id: string;
  name: string;
  key: keyof SettingsUpdateRequest;
  status: keyof SettingsResponse;
}[] = [
  {
    id: "horde",
    name: "AI Horde (free account)",
    key: "horde_api_key",
    status: "has_horde_key",
  },
  {
    id: "local",
    name: "Local server (optional authentication)",
    key: "local_api_key",
    status: "has_local_key",
  },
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
];
export function hasProviderKey(
  settings: SettingsResponse | null,
  provider: string,
) {
  const connection = connections.find((item) => item.id === provider);
  return !!(settings && connection && settings[connection.status]);
}
