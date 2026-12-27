import { useRef } from "react";
import { api } from "../../api/client";
import type { LocalServer } from "../../api/types";
import { AddressField, type SaveSettings } from "./fields";

const ENOUGH_CONTEXT = 8192;
const CONTEXT_SIZES = [4096, 8192, 16384, 32768, 65536, 131072];

const tokens = (count: number) => `${count.toLocaleString()} tokens`;

export function modelCount(server: LocalServer) {
  const count = server.models.length;
  return `${count || "no"} ${count === 1 ? "model" : "models"}`;
}

export const hasModels = (server: LocalServer) => !!server.models.length;

function contextNote(
  provider: string,
  server: LocalServer | undefined,
  limit: number | null | undefined,
  chosen: number,
) {
  if (provider === "ollama" && limit && limit < ENOUGH_CONTEXT)
    return {
      warning: true,
      text: `This model was made for only ${tokens(limit)}, so it forgets earlier parts of the story. Choose one made for ${ENOUGH_CONTEXT.toLocaleString()} or more.`,
    };
  if (server && limit && limit < ENOUGH_CONTEXT)
    return {
      warning: true,
      text: `${server.name} gives this model only ${tokens(limit)}, so it forgets earlier parts of the story. Restart it with ${ENOUGH_CONTEXT.toLocaleString()} or more.`,
    };
  if (server && limit && chosen > limit)
    return {
      warning: false,
      text: `This model can use up to ${tokens(limit)}, so the app uses that.`,
    };
  if (chosen && chosen < ENOUGH_CONTEXT)
    return {
      warning: true,
      text: `Below ${tokens(ENOUGH_CONTEXT)} the model forgets earlier parts of the story.`,
    };
  if (provider === "ollama")
    return {
      warning: false,
      text: "Larger sizes remember more of the story and use more video memory.",
    };
  if (server && !limit)
    return {
      warning: false,
      text: `${server.name} does not report a context size for this model. Load it with ${tokens(ENOUGH_CONTEXT)} or more.`,
    };
  return null;
}

export function LocalServerFields({
  provider,
  address,
  model,
  reasoning,
  contextTokens,
  server,
  onAddress,
  onSave,
  onChecked,
}: {
  provider: string;
  address: string;
  model: string;
  reasoning: string;
  contextTokens: number;
  /** What the server at this address said about itself, once it has answered. */
  server?: LocalServer;
  /** Called with the server too when it answered. */
  onAddress: (address: string, server?: LocalServer) => Promise<unknown>;
  onSave: SaveSettings;
  /** Called without a server when nothing usable answered. */
  onChecked: (address: string, server?: LocalServer) => void;
}) {
  const answered = useRef<LocalServer>(undefined);
  const models = server?.models ?? [];
  // A server with one model answers to any name.
  const chosen =
    !model || models.length === 1
      ? models[0]
      : models.find((entry) => entry.id === model);
  const note = contextNote(
    provider,
    chosen && server,
    chosen?.context_tokens,
    contextTokens,
  );
  const sizes =
    !contextTokens || CONTEXT_SIZES.includes(contextTokens)
      ? CONTEXT_SIZES
      : [...CONTEXT_SIZES, contextTokens].sort((a, b) => a - b);
  return (
    <>
      <AddressField
        key={provider}
        label="Server address"
        value={address}
        check={async (wanted) => {
          answered.current = undefined;
          try {
            const found = await api.checkLocalModels(provider, wanted);
            answered.current = found;
            onChecked(found.base_url, found);
            return {
              base_url: found.base_url,
              message: found.models.length
                ? `Connected to ${found.name}, ${modelCount(found)}`
                : `Connected to ${found.name}, but it has no models yet.`,
            };
          } catch (error) {
            onChecked(wanted);
            throw error;
          }
        }}
        onSave={(wanted) => onAddress(wanted, answered.current)}
      />
      <label>
        Reasoning
        <select
          value={reasoning}
          onChange={(event) =>
            void onSave({ local_reasoning_effort: event.target.value })
          }
        >
          <option value="none">Off</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="default">Server default</option>
        </select>
      </label>
      <div className="field">
        <label>
          Context size
          <select
            value={contextTokens}
            onChange={(event) =>
              void onSave({ local_context_tokens: Number(event.target.value) })
            }
          >
            <option value={0}>
              Automatic
              {chosen && `, ${tokens(chosen.automatic_tokens)}`}
            </option>
            {sizes.map((size) => (
              <option key={size} value={size}>
                {tokens(size)}
              </option>
            ))}
          </select>
        </label>
        {note && (
          <p className={note.warning ? "note note--warning" : "note"}>
            {note.text}
          </p>
        )}
      </div>
    </>
  );
}
