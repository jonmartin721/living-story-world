import { useRef, useState } from "react";
import { api } from "../../api/client";
import type { LocalServer, SettingsUpdateRequest } from "../../api/types";

const ENOUGH_CONTEXT = 8192;
const CONTEXT_SIZES = [4096, 8192, 16384, 32768, 65536, 131072];

const tokens = (count: number) => `${count.toLocaleString()} tokens`;

export function modelCount(server: LocalServer) {
  const count = server.models.length;
  return `${count} ${count === 1 ? "model" : "models"}`;
}

function contextNote(
  provider: string,
  server: LocalServer | undefined,
  limit: number | null | undefined,
  chosen: number,
) {
  if (server && limit && limit < ENOUGH_CONTEXT)
    return {
      warning: true,
      text: `${server.name} gives this model only ${tokens(limit)}, so it forgets earlier parts of the story. Restart it with ${ENOUGH_CONTEXT.toLocaleString()} or more.`,
    };
  if (server && limit && chosen > limit)
    return {
      warning: false,
      text: `${server.name} allows ${tokens(limit)}, so the app uses that.`,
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
  onChange,
  onChecked,
}: {
  provider: string;
  address: string;
  model: string;
  reasoning: string;
  contextTokens: number;
  /** What the server at this address said about itself, once it has answered. */
  server?: LocalServer;
  onAddress: (value: string) => void;
  onChange: (key: keyof SettingsUpdateRequest, value: string | number) => void;
  onChecked: (server: LocalServer) => void;
}) {
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState({ target: "", text: "" });
  const target = `${provider} ${address}`;
  const latest = useRef(target);
  latest.current = target;

  const check = async () => {
    setChecking(true);
    setResult({ target, text: "" });
    try {
      const found = await api.checkLocalModels(provider, address);
      if (latest.current !== target) return;
      onChecked(found);
      onAddress(found.base_url);
      setResult({
        target: `${provider} ${found.base_url}`,
        text: found.models.length
          ? `Connected to ${found.name} · ${modelCount(found)} available`
          : `Connected to ${found.name}, but it has no models yet.`,
      });
    } catch (e) {
      setResult({ target, text: (e as Error).message });
    } finally {
      setChecking(false);
    }
  };

  const used = server?.models.find((entry) => entry.id === model);
  const chosen = used ?? (model ? undefined : server?.models[0]);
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
    <div className="local-connection field-stack">
      <label>
        Server address
        <input
          type="url"
          value={address}
          onChange={(e) => onAddress(e.target.value)}
        />
        <small>This computer or another one on your network.</small>
      </label>
      <button
        className="button button--ghost"
        type="button"
        disabled={checking}
        onClick={() => void check()}
      >
        {checking ? "Checking..." : "Check connection"}
      </button>
      {result.text && result.target === target && (
        <p className="field-note" role="status">
          {result.text}
        </p>
      )}
      <label>
        Reasoning
        <select
          value={reasoning}
          onChange={(e) => onChange("local_reasoning_effort", e.target.value)}
        >
          <option value="none">Off · faster storytelling</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High · slower</option>
          <option value="default">Use server default</option>
        </select>
        <small>
          If your server does not support reasoning controls, choose its
          default.
        </small>
      </label>
      <label>
        Context size
        <select
          value={contextTokens}
          onChange={(e) =>
            onChange("local_context_tokens", Number(e.target.value))
          }
        >
          <option value={0}>
            Automatic
            {chosen && ` · ${tokens(chosen.automatic_tokens)}`}
          </option>
          {sizes.map((size) => (
            <option key={size} value={size}>
              {tokens(size)}
            </option>
          ))}
        </select>
        {note && (
          <small className={note.warning ? "field-warning" : undefined}>
            {note.text}
          </small>
        )}
      </label>
    </div>
  );
}
