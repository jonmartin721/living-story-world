import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type {
  LocalServer,
  LocalServers,
  ProviderCatalog,
  SettingsResponse,
  SettingsUpdateRequest,
  SpeechServer,
} from "../../api/types";
import { Confirmation } from "../../components/Dialog";
import { GuideLink } from "../../components/GuideLink";
import { Link } from "../../components/Link";
import { Page } from "../../components/Page";
import { DisplayOptions } from "../reader/DisplayMenu";
import { displayName, presets, styles } from "../worlds/options";
import { ComfyUIFields } from "./ComfyUIFields";
import { addressKey, connections } from "./connections";
import { KeyField, useTyped, type SaveSettings } from "./fields";
import { hasModels, LocalServerFields, modelCount } from "./LocalServerFields";
import { RunningServers } from "./RunningServers";
import { ServiceFields } from "./ServiceFields";
import { SpeechFields } from "./SpeechFields";

const sections = [
  ["writing", "Writing"],
  ["pictures", "Pictures"],
  ["narration", "Narration"],
  ["display", "Text and colors"],
  ["worlds", "New worlds"],
  ["keys", "API keys"],
];

const NOTHING_RUNNING: LocalServers = { text: [], comfyui: [], speech: [] };

type Address = Pick<LocalServer, "provider" | "base_url">;
type CheckedAddress = Address & { server?: LocalServer };

const sameAddress = (a: Address, b: Address) =>
  a.provider === b.provider && a.base_url === b.base_url;

/** Every change is saved at once. */
export function SettingsPage({
  settings,
  section = "writing",
  onChange,
  onClearKeys,
  onClose,
}: {
  settings: SettingsResponse;
  section?: string;
  onChange: SaveSettings;
  onClearKeys: () => Promise<void>;
  onClose: () => void;
}) {
  const [catalog, setCatalog] = useState<ProviderCatalog | null>(null);
  const [running, setRunning] = useState(NOTHING_RUNNING);
  const [looking, setLooking] = useState(false);
  // The last address someone checked by hand. It wins over the scan.
  const [checked, setChecked] = useState<CheckedAddress | null>(null);
  const [checkedSpeech, setCheckedSpeech] = useState<SpeechServer>();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [clearing, setClearing] = useState(false);
  const tab = useRef<HTMLAnchorElement>(null);
  const hideSaved = useRef<ReturnType<typeof setTimeout>>(undefined);

  /** For fields that show their own errors. */
  const save: SaveSettings = async (change) => {
    setError("");
    await onChange(change);
    setSaved(true);
    clearTimeout(hideSaved.current);
    hideSaved.current = setTimeout(() => setSaved(false), 2000);
  };
  /** Resolves to whether it worked. */
  const change = async (value: SettingsUpdateRequest) => {
    try {
      await save(value);
      return true;
    } catch (reason) {
      setError((reason as Error).message);
      return false;
    }
  };

  const provider = settings.text_provider;
  const local = provider === "ollama" || provider === "local";
  const address = settings[addressKey(provider)] ?? "";
  const servers = checked
    ? [
        ...running.text.filter((entry) => !sameAddress(entry, checked)),
        ...(checked.server ? [checked.server] : []),
      ]
    : running.text;
  const server = servers.find((entry) =>
    sameAddress(entry, { provider, base_url: address }),
  );
  const speech = [
    ...running.speech.filter(
      ({ base_url }) => base_url !== checkedSpeech?.base_url,
    ),
    ...(checkedSpeech ? [checkedSpeech] : []),
  ].map((entry) => ({ ...entry, provider: "speech" }));

  const lookForServers = () => {
    setLooking(true);
    setChecked(null);
    setCheckedSpeech(undefined);
    void api
      .getLocalServers()
      .then(setRunning)
      // The address can still be typed in and checked.
      .catch(() => setRunning(NOTHING_RUNNING))
      .finally(() => setLooking(false));
  };
  const loadCatalog = () => {
    setError("");
    void api
      .getProviders()
      .then(setCatalog)
      .catch((reason: Error) => setError(reason.message));
  };
  useEffect(() => {
    lookForServers();
    loadCatalog();
    return () => clearTimeout(hideSaved.current);
  }, []);

  // On a phone the sections are in one row, which doesn't fit.
  useEffect(
    () =>
      void tab.current?.scrollIntoView?.({
        block: "nearest",
        inline: "center",
      }),
    [section],
  );

  // A context size chosen for one server says nothing about another.
  const followServer = settings.local_context_tokens
    ? { local_context_tokens: 0 }
    : {};
  const instructions = useTyped(settings.global_instructions ?? "", (value) =>
    change({ global_instructions: value }),
  );

  const writingOptions = catalog && {
    ...catalog.text,
    ...(local &&
      server && {
        [provider]: {
          ...catalog.text[provider],
          models: [
            ...catalog.text[provider].models,
            ...server.models.map(({ id }) => ({
              id,
              name: id,
              note: "",
              input_price: null,
              output_price: null,
            })),
          ],
        },
      }),
  };

  const content = () => {
    if (section === "display")
      return (
        <DisplayOptions
          settings={settings}
          onChange={(value) => void change(value)}
        />
      );
    if (section === "worlds")
      return (
        <>
          <label>
            Story type
            <select
              value={settings.default_preset}
              onChange={(event) =>
                void change({ default_preset: event.target.value })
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
            Art style
            <select
              value={settings.default_style_pack}
              onChange={(event) =>
                void change({ default_style_pack: event.target.value })
              }
            >
              {styles.map((value) => (
                <option key={value} value={value}>
                  {displayName(value)}
                </option>
              ))}
            </select>
          </label>
          <p className="note note--path">
            Worlds are saved in {settings.worlds_folder}
          </p>
        </>
      );
    if (section === "keys")
      return (
        <>
          <p className="note">
            Keys are stored on this computer and only sent to their own service.
          </p>
          {connections.map((connection) => (
            <KeyField
              key={connection.id}
              connection={connection}
              settings={settings}
              onSave={save}
            />
          ))}
          <button
            type="button"
            className="button button--quiet form__start"
            disabled={!connections.some(({ status }) => settings[status])}
            onClick={() => setClearing(true)}
          >
            Delete all keys
          </button>
        </>
      );
    if (section === "narration")
      return (
        <>
          <RunningServers
            servers={speech}
            current={{
              provider: "speech",
              base_url: settings.speech_base_url,
            }}
            looking={looking}
            missing="No speech server is running on this computer."
            describe={({ voices }) =>
              `${voices.length} ${voices.length === 1 ? "voice" : "voices"}`
            }
            onUse={({ base_url }) =>
              void change({ speech_base_url: base_url, speech_voice: "" })
            }
            onLook={lookForServers}
          />
          {!speech.length && !looking && (
            <GuideLink section="narration">How to get Kokoro</GuideLink>
          )}
          <SpeechFields
            address={settings.speech_base_url}
            voice={settings.speech_voice}
            server={speech.find(
              ({ base_url }) => base_url === settings.speech_base_url,
            )}
            onSave={save}
            onChecked={setCheckedSpeech}
          />
        </>
      );
    if (!catalog)
      return error ? (
        <button
          type="button"
          className="button form__start"
          onClick={loadCatalog}
        >
          Try again
        </button>
      ) : null;
    if (section === "pictures")
      return (
        <>
          <RunningServers
            servers={running.comfyui.map((base_url) => ({
              provider: "comfyui",
              name: "ComfyUI",
              base_url,
            }))}
            current={{
              provider: settings.image_provider,
              base_url: settings.comfyui_base_url ?? "",
            }}
            looking={looking}
            missing={
              settings.image_provider === "comfyui"
                ? "ComfyUI did not answer on this computer. Start it, then look again."
                : undefined
            }
            onUse={({ base_url }) =>
              void change({
                image_provider: "comfyui",
                comfyui_base_url: base_url,
                default_image_model: catalog.image.comfyui.models[0].id,
              })
            }
            onLook={lookForServers}
          />
          <ServiceFields
            options={catalog.image}
            provider={settings.image_provider}
            model={settings.default_image_model}
            settings={settings}
            reviewedOn={catalog.reviewed_on}
            onChange={(image_provider, default_image_model) =>
              change({ image_provider, default_image_model })
            }
            onSave={save}
          />
          {settings.image_provider === "comfyui" && (
            <ComfyUIFields
              address={settings.comfyui_base_url ?? ""}
              workflow={settings.comfyui_workflow ?? ""}
              promptNode={settings.comfyui_prompt_node ?? ""}
              onSave={save}
            />
          )}
        </>
      );
    return (
      <>
        <RunningServers
          servers={servers}
          current={{ provider, base_url: address }}
          looking={looking}
          missing={
            local
              ? "No model server answered on this computer. Start one, then look again."
              : undefined
          }
          describe={modelCount}
          ready={hasModels}
          onUse={(found) =>
            void change({
              ...followServer,
              text_provider: found.provider,
              [addressKey(found.provider)]: found.base_url,
              default_text_model: found.models[0]?.id ?? "",
            })
          }
          onLook={lookForServers}
        />
        <ServiceFields
          options={writingOptions!}
          provider={provider}
          model={settings.default_text_model}
          settings={settings}
          reviewedOn={catalog.reviewed_on}
          onChange={(text_provider, default_text_model) =>
            change({
              ...(text_provider === provider ? {} : followServer),
              text_provider,
              default_text_model,
            })
          }
          onSave={save}
        />
        {local && (
          <LocalServerFields
            provider={provider}
            address={address}
            model={settings.default_text_model}
            reasoning={settings.local_reasoning_effort ?? "none"}
            contextTokens={settings.local_context_tokens ?? 0}
            server={server}
            onAddress={(value, found) =>
              save({
                ...followServer,
                [addressKey(provider)]: value,
                // It may not have the model of the server before it.
                ...(found &&
                  !found.models.some(
                    ({ id }) => id === settings.default_text_model,
                  ) && { default_text_model: "" }),
              })
            }
            onSave={change}
            onChecked={(base_url, found) =>
              setChecked({ provider, base_url, server: found })
            }
          />
        )}
        <label>
          Instructions for every world
          <textarea rows={5} maxLength={10000} {...instructions} />
        </label>
      </>
    );
  };

  return (
    <Page
      title="Settings"
      onBack={onClose}
      actions={
        <span className="saved" role="status">
          {saved && "Saved"}
        </span>
      }
    >
      <div className="settings">
        <nav aria-label="Settings">
          {sections.map(([id, name]) => (
            <Link
              key={id}
              ref={section === id ? tab : undefined}
              replace
              to={{ page: "settings", section: id }}
              aria-current={section === id ? "page" : undefined}
              onClick={() => setError("")}
            >
              {name}
            </Link>
          ))}
        </nav>
        <main className="form" key={section}>
          <h2>{sections.find(([id]) => id === section)?.[1]}</h2>
          {error && (
            <p className="note note--warning" role="alert">
              {error}
            </p>
          )}
          {content()}
          <a
            className="note link"
            href="/licenses.txt"
            target="_blank"
            rel="noreferrer"
          >
            Licenses
          </a>
        </main>
      </div>
      {clearing && (
        <Confirmation
          title="Delete all API keys?"
          action="Delete keys"
          onClose={() => setClearing(false)}
          onConfirm={() =>
            void onClearKeys().catch((reason: Error) =>
              setError(reason.message),
            )
          }
        >
          {!!Object.keys(settings.key_variables).length &&
            "Keys set in the environment stay."}
        </Confirmation>
      )}
    </Page>
  );
}
