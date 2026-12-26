import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type {
  LocalServer,
  LocalServers,
  ProviderCatalog,
  SettingsResponse,
  SettingsUpdateRequest,
  SpeechServer,
} from "../../api/types";
import { Workspace } from "../../components/Workspace";
import { Dialog } from "../../components/Dialog";
import { useUnsavedChanges } from "../../hooks/useUnsavedChanges";
import { displayName, presets, styles } from "../worlds/options";
import { connections, hasProviderKey } from "./connections";
import { ProviderFields } from "./ProviderFields";
import { ComfyUIFields } from "./ComfyUIFields";
import { LocalServerFields, modelCount } from "./LocalServerFields";
import { RunningServers } from "./RunningServers";
import { SpeechFields } from "./SpeechFields";

type Props = {
  settings: SettingsResponse | null;
  busy: boolean;
  onSave: (value: SettingsUpdateRequest) => Promise<void> | void;
  onClearKeys: () => Promise<void> | void;
  onClose?: () => void;
  onAppearance?: () => void;
};

const NOTHING_RUNNING: LocalServers = { text: [], comfyui: [], speech: [] };

type Address = Pick<LocalServer, "provider" | "base_url">;
type CheckedAddress = Address & { server?: LocalServer };

const addressKey = (provider?: string) =>
  provider === "ollama" ? "ollama_base_url" : "local_base_url";
const sameAddress = (a: Address, b: Address) =>
  a.provider === b.provider && a.base_url === b.base_url;

export function SettingsPanel({
  settings,
  busy,
  onSave,
  onClearKeys,
  onClose = () => {},
  onAppearance,
}: Props) {
  const [changes, setChanges] = useState<SettingsUpdateRequest>({});
  const [section, setSection] = useState("generation");
  const [catalog, setCatalog] = useState<ProviderCatalog | null>(null);
  const [catalogError, setCatalogError] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [clearConfirm, setClearConfirm] = useState(false);
  const [running, setRunning] = useState<LocalServers>(NOTHING_RUNNING);
  const [looking, setLooking] = useState(false);
  // The last address someone checked by hand. It wins over the scan.
  const [checked, setChecked] = useState<CheckedAddress | null>(null);
  const [checkedSpeech, setCheckedSpeech] = useState<SpeechServer>();
  const dirtyCount = Object.keys(changes).length;
  const guard = useUnsavedChanges(dirtyCount > 0, () => {
    if (!busy) onClose();
  });
  const form = { ...settings, ...changes };
  const local =
    form.text_provider === "ollama" || form.text_provider === "local";
  const address = form[addressKey(form.text_provider)] ?? "";
  const servers = checked
    ? [
        ...running.text.filter((entry) => !sameAddress(entry, checked)),
        ...(checked.server ? [checked.server] : []),
      ]
    : running.text;
  const server = servers.find(
    (entry) =>
      entry.provider === form.text_provider && entry.base_url === address,
  );
  const speech = [
    ...running.speech.filter(
      (entry) => entry.base_url !== checkedSpeech?.base_url,
    ),
    ...(checkedSpeech ? [checkedSpeech] : []),
  ].map((entry) => ({ ...entry, provider: "speech" }));
  // The scan tries the saved addresses and this computer's usual ports.
  const typedAddress =
    local && address !== settings?.[addressKey(form.text_provider)];
  const textOptions =
    catalog && local && server
      ? {
          ...catalog.text,
          [server.provider]: {
            ...catalog.text[server.provider],
            models: [
              ...catalog.text[server.provider].models,
              ...server.models.map(({ id }) => ({
                id,
                name: id,
                note: `Installed in ${server.name}`,
                input_price: 0,
                output_price: 0,
              })),
            ],
          },
        }
      : catalog?.text;

  const lookForServers = () => {
    setLooking(true);
    if (!typedAddress) setChecked(null);
    if (form.speech_base_url === settings?.speech_base_url)
      setCheckedSpeech(undefined);
    void api
      .getLocalServers()
      .then(setRunning)
      // The address can still be typed in and checked.
      .catch(() => setRunning(NOTHING_RUNNING))
      .finally(() => setLooking(false));
  };
  useEffect(lookForServers, []);
  const loadCatalog = () => {
    setCatalogError("");
    void api
      .getProviders()
      .then(setCatalog)
      .catch((e: Error) => setCatalogError(e.message));
  };
  useEffect(loadCatalog, []);
  const change = (
    key: keyof SettingsUpdateRequest,
    value: string | number,
  ) => {
    setSaved(false);
    setChanges((current) => {
      const next = { ...current, [key]: value };
      const original = settings?.[key as keyof SettingsResponse] ?? "";
      if (value === original) delete next[key];
      return next;
    });
  };
  // A context size chosen for one server says nothing about another.
  const followServer = () => {
    if (form.local_context_tokens) change("local_context_tokens", 0);
  };
  const save = async () => {
    setError("");
    try {
      // The server resets a model that is not sent along with a new provider.
      const complete = { ...changes };
      if (changes.text_provider)
        complete.default_text_model = form.default_text_model;
      if (changes.image_provider)
        complete.default_image_model = form.default_image_model;
      await onSave(complete);
      setChanges({});
      setSaved(true);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Workspace wide title="Settings" onBack={guard.close}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <div className="settings-workspace">
          <nav className="settings-nav" aria-label="Settings sections">
            {[
              ["generation", "Story generation"],
              ["worlds", "New worlds"],
              ["connections", "Connections"],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-current={section === id ? "page" : undefined}
                onClick={() => {
                  setSection(id);
                  setError("");
                }}
              >
                {label}
              </button>
            ))}
            {onAppearance && (
              <button
                className="settings-nav__secondary"
                type="button"
                onClick={() => {
                  if (!dirtyCount) onAppearance();
                  else
                    setError(
                      "Save your changes or go back before opening reading appearance.",
                    );
                }}
              >
                Reading appearance ↗
              </button>
            )}
          </nav>
          <fieldset disabled={busy} className="settings-content">
            {!settings ? (
              <p role="status">Loading your settings...</p>
            ) : (
              <>
                {section === "generation" && (
                  <>
                    <div className="section-intro">
                      <h2>Story generation</h2>
                      <p>Existing worlds keep their saved model overrides.</p>
                    </div>
                    {catalogError && (
                      <div className="inline-error" role="alert">
                        {catalogError}{" "}
                        <button
                          type="button"
                          className="text-button"
                          onClick={loadCatalog}
                        >
                          Retry model list
                        </button>
                      </div>
                    )}
                    {!catalog && !catalogError && (
                      <p role="status">Loading available services...</p>
                    )}
                    {catalog &&
                      (
                        [
                          ["text", "Writing"],
                          ["image", "Illustrations"],
                        ] as const
                      ).map(([kind, title]) => (
                        <section className="setting-section" key={kind}>
                          <div>
                            <h3>{title}</h3>
                          </div>
                          <div>
                            {kind === "text" ? (
                              <RunningServers
                                servers={servers}
                                current={{
                                  provider: form.text_provider ?? "",
                                  base_url: address,
                                }}
                                looking={looking}
                                missing={
                                  local
                                    ? "No model server answered on this computer. Start one, then look again."
                                    : undefined
                                }
                                describe={modelCount}
                                onUse={(found) => {
                                  followServer();
                                  change("text_provider", found.provider);
                                  change(
                                    addressKey(found.provider),
                                    found.base_url,
                                  );
                                  change(
                                    "default_text_model",
                                    found.models[0]?.id ?? "",
                                  );
                                }}
                                onLook={lookForServers}
                              />
                            ) : (
                              <RunningServers
                                servers={running.comfyui.map((base_url) => ({
                                  provider: "comfyui",
                                  name: "ComfyUI",
                                  base_url,
                                }))}
                                current={{
                                  provider: form.image_provider ?? "",
                                  base_url: form.comfyui_base_url ?? "",
                                }}
                                looking={looking}
                                missing={
                                  form.image_provider === "comfyui"
                                    ? "ComfyUI did not answer on this computer. Start it, then look again."
                                    : undefined
                                }
                                onUse={(found) => {
                                  change("image_provider", "comfyui");
                                  change("comfyui_base_url", found.base_url);
                                  change(
                                    "default_image_model",
                                    catalog.image.comfyui.models[0].id,
                                  );
                                }}
                                onLook={lookForServers}
                              />
                            )}
                            <ProviderFields
                              label={title}
                              options={
                                kind === "text" ? textOptions! : catalog.image
                              }
                              provider={form[`${kind}_provider`] ?? ""}
                              model={form[`default_${kind}_model`] ?? ""}
                              hasKey={hasProviderKey(
                                settings,
                                form[`${kind}_provider`] ?? "",
                              )}
                              onConnections={() => setSection("connections")}
                              onChange={(provider, model) => {
                                if (
                                  kind === "text" &&
                                  provider !== form.text_provider
                                )
                                  followServer();
                                change(`${kind}_provider`, provider);
                                change(`default_${kind}_model`, model);
                              }}
                            />
                            {kind === "text" && local && (
                              <LocalServerFields
                                provider={form.text_provider!}
                                address={address}
                                model={form.default_text_model ?? ""}
                                reasoning={
                                  form.local_reasoning_effort ?? "none"
                                }
                                contextTokens={form.local_context_tokens ?? 0}
                                server={server}
                                onAddress={(value) =>
                                  change(addressKey(form.text_provider), value)
                                }
                                onChange={change}
                                onChecked={(base_url, found) =>
                                  setChecked({
                                    provider: form.text_provider!,
                                    base_url,
                                    server: found,
                                  })
                                }
                              />
                            )}
                            {kind === "image" &&
                              form.image_provider === "comfyui" && (
                                <ComfyUIFields
                                  address={
                                    form.comfyui_base_url ??
                                    "http://127.0.0.1:8188"
                                  }
                                  workflow={form.comfyui_workflow ?? ""}
                                  promptNode={form.comfyui_prompt_node ?? ""}
                                  onChange={change}
                                />
                              )}
                          </div>
                        </section>
                      ))}
                    <section className="setting-section">
                      <div>
                        <h3>Narration</h3>
                      </div>
                      <div>
                        <RunningServers
                          servers={speech}
                          current={{
                            provider: "speech",
                            base_url: form.speech_base_url ?? "",
                          }}
                          looking={looking}
                          describe={({ voices }) =>
                            `${voices.length} ${voices.length === 1 ? "voice" : "voices"}`
                          }
                          onUse={(found) => {
                            change("speech_base_url", found.base_url);
                            change("speech_voice", "");
                          }}
                          onLook={lookForServers}
                        />
                        {!speech.length && !looking && (
                          <a
                            className="provider-link"
                            href="https://github.com/jonmartin721/living-story-world#narration"
                            target="_blank"
                            rel="noreferrer"
                          >
                            How to get Kokoro
                          </a>
                        )}
                        <SpeechFields
                          address={form.speech_base_url ?? ""}
                          voice={form.speech_voice ?? ""}
                          server={speech.find(
                            (entry) => entry.base_url === form.speech_base_url,
                          )}
                          onChange={change}
                          onChecked={setCheckedSpeech}
                        />
                      </div>
                    </section>
                    <details className="advanced-fields">
                      <summary>
                        Writing instructions <span>Optional</span>
                      </summary>
                      <label>
                        Instructions for every world
                        <textarea
                          rows={5}
                          maxLength={10000}
                          value={form.global_instructions ?? ""}
                          onChange={(e) =>
                            change("global_instructions", e.target.value)
                          }
                        />
                      </label>
                    </details>
                    {catalog && (
                      <p className="field-note">
                        Standard USD pricing reviewed {catalog.reviewed_on}.
                        Estimates exclude caching and account discounts. Free
                        tiers have limits.
                      </p>
                    )}
                  </>
                )}
                {section === "worlds" && (
                  <>
                    <div className="section-intro">
                      <h2>New worlds</h2>
                      <p>Defaults for newly created worlds.</p>
                    </div>
                    <section className="setting-section">
                      <div>
                        <h3>Story and art</h3>
                      </div>
                      <div className="field-stack">
                        <label>
                          Default story tone
                          <select
                            value={form.default_preset ?? ""}
                            onChange={(e) =>
                              change("default_preset", e.target.value)
                            }
                          >
                            {presets.map((value) => (
                              <option key={value} value={value}>
                                {displayName(value)}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Default art style
                          <select
                            value={form.default_style_pack ?? ""}
                            onChange={(e) =>
                              change("default_style_pack", e.target.value)
                            }
                          >
                            {styles.map((value) => (
                              <option key={value} value={value}>
                                {displayName(value)}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                    </section>
                  </>
                )}
                {section === "connections" && (
                  <>
                    <div className="section-intro">
                      <h2>Connections</h2>
                      <p>
                        Add keys only for services you want to use. Keys are
                        stored on this computer and used with the selected
                        service. A saved key has not necessarily been verified.
                      </p>
                    </div>
                    <div className="connections-list">
                      {connections.map((connection) => (
                        <details key={connection.id} className="connection-row">
                          <summary>
                            <span>{connection.name}</span>
                            <span className="connection-hint">
                              <i
                                className={`status-dot ${settings[connection.status] ? "status-dot--ready" : ""}`}
                              />
                              {settings[connection.status]
                                ? "Key saved"
                                : "Not configured"}
                            </span>
                          </summary>
                          <label>
                            {connection.name} API key
                            <input
                              type="password"
                              autoComplete="new-password"
                              spellCheck={false}
                              value={changes[connection.key] ?? ""}
                              placeholder={
                                settings[connection.status]
                                  ? "Paste a replacement key"
                                  : "Paste your API key"
                              }
                              onChange={(e) =>
                                change(connection.key, e.target.value)
                              }
                            />
                            <small>
                              Leave blank to keep the existing key. Stored in
                              your local settings file.
                            </small>
                          </label>
                        </details>
                      ))}
                    </div>
                    <div className="connection-removal">
                      <p>Remove saved keys for all services.</p>
                      <button
                        type="button"
                        className="text-button danger-text"
                        disabled={busy}
                        onClick={() => setClearConfirm(true)}
                      >
                        Clear all API keys...
                      </button>
                    </div>
                  </>
                )}
              </>
            )}
          </fieldset>
        </div>
        <footer className="save-bar">
          <div aria-live="polite">
            {error ? (
              <p className="inline-error" role="alert">
                {error}
              </p>
            ) : saved ? (
              "Changes saved"
            ) : dirtyCount ? (
              `${dirtyCount} unsaved ${dirtyCount === 1 ? "change" : "changes"}`
            ) : (
              "All changes saved"
            )}
          </div>
          <div className="save-bar__actions">
            <button
              type="button"
              className="button button--ghost"
              disabled={busy}
              onClick={guard.close}
            >
              Cancel
            </button>
            <button
              className="button"
              type="submit"
              disabled={busy || !dirtyCount}
            >
              {busy ? "Saving..." : "Save changes"}
            </button>
          </div>
        </footer>
      </form>
      {guard.confirmation}
      {clearConfirm && (
        <Dialog
          title="Clear all API keys?"
          onClose={() => setClearConfirm(false)}
        >
          <p>
            This removes keys from the app settings and this server session.
            Keys supplied by an environment file may return after a restart.
          </p>
          <div className="editor__actions">
            <button
              type="button"
              className="button button--ghost"
              onClick={() => setClearConfirm(false)}
            >
              Keep keys
            </button>
            <button
              type="button"
              className="button button--danger"
              disabled={busy}
              onClick={async () => {
                try {
                  await onClearKeys();
                  setClearConfirm(false);
                  setChanges((current) =>
                    Object.fromEntries(
                      Object.entries(current).filter(
                        ([key]) => !connections.some((c) => c.key === key),
                      ),
                    ),
                  );
                } catch (e) {
                  setError((e as Error).message);
                  setClearConfirm(false);
                }
              }}
            >
              Clear keys
            </button>
          </div>
        </Dialog>
      )}
    </Workspace>
  );
}
