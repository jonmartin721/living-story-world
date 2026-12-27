import type { ChapterOptions, SettingsResponse } from "../../api/types";
import { addressKey, connectionOf } from "./connections";

// This computer, the network at home and private ones such as Tailscale
const nearby =
  /^(localhost|\[::1\]|(127|10|192\.168|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\..+|[^.]+|.+\.(local|lan|home|internal|ts\.net))$/;

function hostAway(address?: string) {
  if (!address || !URL.canParse(address)) return [];
  const { hostname } = new URL(address);
  return nearby.test(hostname) ? [] : [hostname];
}

/** The services outside the reader's own network that a chapter is sent to. */
export function servicesAway(
  settings: SettingsResponse,
  { no_images }: ChapterOptions,
) {
  const { text_provider: text, image_provider: pictures } = settings;
  const named = (provider: string) => connectionOf(provider)?.name ?? provider;
  const writer =
    text === "ollama" || text === "local"
      ? hostAway(settings[addressKey(text)])
      : [named(text)];
  if (no_images || pictures === "none") return writer;
  const painter =
    pictures === "comfyui"
      ? hostAway(settings.comfyui_base_url)
      : [named(pictures)];
  return [...new Set([...writer, ...painter])];
}
