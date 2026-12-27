import { Dices, Undo2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type {
  SettingsResponse,
  WorldChanges,
  WorldDetail,
} from "../../api/types";
import { Page } from "../../components/Page";
import { Segments } from "../../components/Segments";
import { useUnsavedChanges } from "../../hooks/useUnsavedChanges";
import { displayName, presets, styles, styleSample } from "./options";

const audiences = ["general", "teen", "mature", "explicit"];
const named = (values: string[]) =>
  values.map((value) => ({ value, label: displayName(value) }));

function initialValue(
  world: WorldDetail | undefined,
  settings: SettingsResponse,
): WorldChanges {
  const saved = world?.config;
  return {
    title: saved?.title ?? "",
    theme: saved?.theme ?? "",
    style_pack: saved?.style_pack ?? settings.default_style_pack,
    maturity_level: saved?.maturity_level ?? "general",
    preset: saved?.preset ?? settings.default_preset,
    enable_choices: saved?.enable_choices ?? true,
    memory: saved?.memory ?? "",
    authors_note: saved?.authors_note ?? "",
    world_instructions: saved?.world_instructions ?? "",
    ...(saved && {
      text_model: saved.text_model,
      image_model: saved.image_model,
    }),
  };
}

export function WorldEditor({
  world,
  settings,
  onSubmit,
  onClose,
}: {
  /** The world to edit. Left out for a new one. */
  world?: WorldDetail;
  settings: SettingsResponse;
  /** write is whether to start with the first chapter. */
  onSubmit: (value: WorldChanges, write: boolean) => Promise<void>;
  onClose: () => void;
}) {
  const [value, setValue] = useState(() => initialValue(world, settings));
  const [baseline] = useState(() => JSON.stringify(value));
  const [beforeIdea, setBeforeIdea] = useState<WorldChanges | null>(null);
  const [isSample, setIsSample] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const left = useRef(false);
  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
    };
  }, []);
  const guard = useUnsavedChanges(
    !saving && JSON.stringify(value) !== baseline,
  );
  const set = (change: Partial<WorldChanges>) =>
    setValue((before) => ({ ...before, ...change }));

  const latest = useRef(value);
  latest.current = value;

  const getIdea = async () => {
    setThinking(true);
    setError("");
    try {
      const { is_sample, ...idea } = await api.getRandomWorld(
        value.maturity_level!,
      );
      if (left.current) return;
      const now = latest.current;
      setBeforeIdea(now);
      // What was typed in the meantime stays.
      const unchanged = Object.entries(idea).filter(([name]) => {
        const field = name as keyof WorldChanges;
        return now[field] === value[field];
      });
      set(Object.fromEntries(unchanged));
      setIsSample(!!is_sample);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setThinking(false);
    }
  };
  const submit = async (write: boolean) => {
    const title = value.title.trim();
    const theme = value.theme.trim();
    if (!title || !theme) return;
    setSaving(true);
    setError("");
    try {
      await onSubmit({ ...value, title, theme }, write);
    } catch (reason) {
      setError((reason as Error).message);
      setSaving(false);
    }
  };
  /** Says when a model saved in the world belongs to another service. */
  const unused = (kind: "text" | "image") => {
    const model = world?.config[`${kind}_model`];
    return (
      !!model &&
      value[`${kind}_model`] === model &&
      !world?.config[`${kind}_model_providers`]?.includes(
        settings[`${kind}_provider`],
      ) && (
        <small>Not used. This model belongs to another service.</small>
      )
    );
  };
  const incomplete = !value.title.trim() || !value.theme.trim();

  return (
    <Page
      title={world ? "Edit world" : "New world"}
      onBack={() => guard.leave(onClose)}
      actions={
        !world && (
          <>
            {beforeIdea && (
              <button
                type="button"
                className="text-button"
                aria-label="Undo"
                disabled={thinking}
                onClick={() => {
                  setValue(beforeIdea);
                  setBeforeIdea(null);
                  setIsSample(false);
                }}
              >
                <Undo2 />
                <span>Undo</span>
              </button>
            )}
            <button
              type="button"
              className="button button--quiet"
              disabled={thinking || saving}
              onClick={() => void getIdea()}
            >
              {thinking ? <i className="spinner" /> : <Dices />}
              {thinking
                ? "Thinking"
                : beforeIdea
                  ? "Another idea"
                  : "Random idea"}
            </button>
          </>
        )
      }
    >
      <form
        className="form form--page"
        onSubmit={(event) => {
          event.preventDefault();
          void submit(!world);
        }}
      >
        <fieldset disabled={saving}>
          {isSample && (
            <p className="note note--warning" role="status">
              Your writing model did not answer, so this is a built-in example.
            </p>
          )}
          <label>
            Title
            <input
              className="form__title"
              required
              autoFocus={!world}
              maxLength={200}
              value={value.title}
              onChange={(event) => set({ title: event.target.value })}
            />
          </label>
          <label>
            Premise
            <textarea
              required
              maxLength={1000}
              rows={4}
              placeholder="Where it is, who is there and what is about to happen"
              value={value.theme}
              onChange={(event) => set({ theme: event.target.value })}
            />
          </label>
          <h2>Story type</h2>
          <Segments
            label="Story type"
            className="chips"
            options={named(presets)}
            value={value.preset}
            onChange={(preset) => set({ preset })}
          />
          <h2>Art style</h2>
          <Segments
            label="Art style"
            className="samples"
            options={named(styles).map((style) => ({
              ...style,
              show: (
                <span>
                  <img src={styleSample(style.value)} alt="" loading="lazy" />
                  {style.label}
                </span>
              ),
            }))}
            value={value.style_pack}
            onChange={(style_pack) => set({ style_pack })}
          />
          <h2>Audience</h2>
          <Segments
            label="Audience"
            options={named(audiences)}
            value={value.maturity_level}
            onChange={(maturity_level) => set({ maturity_level })}
          />
          <label className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={value.enable_choices}
              onChange={(event) =>
                set({ enable_choices: event.target.checked })
              }
            />
            Offer choices at the end of each chapter
          </label>
          <details open={!!world}>
            <summary>More details</summary>
            <label>
              Things the story must remember
              <textarea
                rows={4}
                maxLength={10000}
                value={value.memory}
                onChange={(event) => set({ memory: event.target.value })}
              />
            </label>
            <label>
              Author's note
              <textarea
                rows={2}
                maxLength={5000}
                value={value.authors_note}
                onChange={(event) => set({ authors_note: event.target.value })}
              />
            </label>
            <label>
              Writing instructions
              <textarea
                rows={3}
                maxLength={5000}
                value={value.world_instructions}
                onChange={(event) =>
                  set({ world_instructions: event.target.value })
                }
              />
            </label>
            {world && (
              <>
                <label>
                  Writing model
                  <input
                    value={value.text_model ?? ""}
                    maxLength={500}
                    spellCheck={false}
                    placeholder="The one in Settings"
                    onChange={(event) =>
                      set({ text_model: event.target.value })
                    }
                  />
                  {unused("text")}
                </label>
                <label>
                  Picture model
                  <input
                    value={value.image_model ?? ""}
                    maxLength={500}
                    spellCheck={false}
                    placeholder="The one in Settings"
                    onChange={(event) =>
                      set({ image_model: event.target.value })
                    }
                  />
                  {unused("image")}
                </label>
              </>
            )}
          </details>
        </fieldset>
        <footer className="form__footer">
          {error && (
            <p className="note note--warning" role="alert">
              {error}
            </p>
          )}
          <button
            type="submit"
            className="cta"
            disabled={saving || incomplete}
          >
            {saving
              ? "Saving"
              : world
                ? "Save"
                : "Write the first chapter"}
          </button>
          {!world && (
            <button
              type="button"
              className="button button--quiet"
              disabled={saving || incomplete}
              onClick={() => void submit(false)}
            >
              Only create
            </button>
          )}
        </footer>
      </form>
      {guard.confirmation}
    </Page>
  );
}
