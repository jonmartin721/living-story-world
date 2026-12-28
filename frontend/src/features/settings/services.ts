import type {
  ChapterOptions,
  Services,
  SettingsResponse,
} from "../../api/types";
import { addressKey, connectionOf } from "./connections";

// This computer, the network at home and private ones such as Tailscale
const nearby =
  /^(localhost|\[::1\]|(127|10|192\.168|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\..+|[^.]+|.+\.(local|lan|home|internal|ts\.net))$/;

/** The name of a service outside the reader's own network, or nothing. */
function away(provider: string, address: string) {
  if (provider === "none") return "";
  if (!address) return connectionOf(provider)?.name ?? provider;
  if (!URL.canParse(address)) return "";
  const { hostname } = new URL(address);
  return nearby.test(hostname) ? "" : hostname;
}

/** What writes and illustrates a chapter with these settings. */
export function servicesOf(
  settings: SettingsResponse,
  { no_images }: ChapterOptions,
): Services {
  const { text_provider: text, image_provider } = settings;
  const pictures = no_images ? "none" : image_provider;
  return {
    text_provider: text,
    text_address:
      text === "ollama" || text === "local" ? settings[addressKey(text)] : "",
    image_provider: pictures,
    image_address: pictures === "comfyui" ? settings.comfyui_base_url : "",
  };
}

/** What draws outside the reader's network now, but not before, or nothing. */
export function newPainter(before: Services, now: Services) {
  const painter = away(now.image_provider, now.image_address);
  return painter === away(before.image_provider, before.image_address)
    ? ""
    : painter;
}

/** What a chapter would now leave the reader's network for, but not before, such as "written by OpenAI". */
export function newlyAway(before: Services, now: Services) {
  const writer = away(now.text_provider, now.text_address);
  const painter = newPainter(before, now);
  const parts = [];
  if (writer && writer !== away(before.text_provider, before.text_address))
    parts.push(["written", writer]);
  if (painter) parts.push(["illustrated", painter]);
  if (parts.length === 2 && writer === painter)
    return `written and illustrated by ${writer}`;
  return parts.map(([done, service]) => `${done} by ${service}`).join(" and ");
}
