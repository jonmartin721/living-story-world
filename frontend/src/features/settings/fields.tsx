import {
  useEffect,
  useId,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
} from "react";
import type { SettingsResponse, SettingsUpdateRequest } from "../../api/types";
import type { Connection } from "./connections";

export type SaveSettings = (change: SettingsUpdateRequest) => Promise<unknown>;

/** Text that is saved when its field is left. It stays when onSave resolves to false. */
export function useTyped(
  value: string,
  onSave: (value: string) => Promise<boolean | void>,
) {
  const [typed, setTyped] = useState(value);
  const saved = useRef(value);
  saved.current = value;
  const saving = useRef<string | null>(null);
  useEffect(() => {
    // The old value comes back when saving fails.
    if (saving.current === null) setTyped(value);
  }, [value]);
  const save = async () => {
    if (typed === value || typed === saving.current) return;
    saving.current = typed;
    const worked = await onSave(typed);
    if (saving.current !== typed) return;
    saving.current = null;
    // It can be saved in another form, for example without spaces at the end.
    if (worked !== false)
      setTyped((now) => (now === typed ? saved.current : now));
  };
  // The page can be left without leaving the field, with the browser's Back button.
  const latest = useRef(save);
  latest.current = save;
  useEffect(() => () => void latest.current(), []);
  return {
    value: typed,
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setTyped(event.target.value),
    onBlur: () => void save(),
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key === "Enter" && event.currentTarget.tagName === "INPUT")
        void save();
    },
  };
}

/** The address of a server, which is tried as soon as it is entered. */
export function AddressField({
  label,
  value,
  check,
  onSave,
}: {
  label: string;
  value: string;
  /** Resolves to the address that answered and what to say about it. */
  check: (address: string) => Promise<{ base_url: string; message: string }>;
  onSave: SaveAddress;
}) {
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState({ failed: false, text: "" });
  const gone = useRef(false);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  const tryAddress = async (address: string) => {
    setChecking(true);
    setResult({ failed: false, text: "" });
    let answer = { failed: false, text: "" };
    try {
      const { base_url, message } = await check(address);
      answer.text = message;
      // The server may answer at a longer address than the one typed in.
      if (base_url !== value) await onSave(base_url);
    } catch (error) {
      answer = { failed: true, text: (error as Error).message };
      // The server can be started later.
      if (address !== value) await onSave(address).catch(() => {});
    }
    if (gone.current) return;
    setResult(answer);
    setChecking(false);
  };
  const typed = useTyped(value, (address) => tryAddress(address.trim()));
  const id = useId();

  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="field__row">
        <input
          id={id}
          type="url"
          spellCheck={false}
          disabled={checking}
          {...typed}
        />
        <button
          type="button"
          className="button button--quiet"
          disabled={checking}
          onClick={() => void tryAddress(typed.value.trim())}
        >
          {checking ? "Checking" : "Check"}
        </button>
      </div>
      {result.text && (
        <p
          className={result.failed ? "note note--warning" : "note"}
          role={result.failed ? "alert" : "status"}
        >
          {result.text}
        </p>
      )}
    </div>
  );
}
type SaveAddress = (address: string) => Promise<unknown>;

export function KeyField({
  connection,
  settings,
  onSave,
}: {
  connection: Connection;
  settings: SettingsResponse;
  onSave: SaveSettings;
}) {
  const variable = settings.key_variables[connection.id];
  const saved = settings[connection.status];
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const id = useId();
  return (
    <form
      className="field"
      onSubmit={async (event) => {
        event.preventDefault();
        setError("");
        try {
          await onSave({ [connection.key]: key.trim() });
          setKey("");
        } catch (reason) {
          setError((reason as Error).message);
        }
      }}
    >
      <label htmlFor={id}>{connection.name} API key</label>
      <div className="field__row">
        <input
          id={id}
          type="password"
          autoComplete="new-password"
          spellCheck={false}
          maxLength={200}
          disabled={!!variable}
          placeholder={
            variable
              ? `Set by ${variable}`
              : saved
                ? "Saved. Paste another to replace it"
                : ""
          }
          value={key}
          onChange={(event) => setKey(event.target.value)}
        />
        <button
          type="submit"
          className="button button--quiet"
          aria-label={`Save key for ${connection.name}`}
          disabled={!key.trim()}
        >
          Save key
        </button>
      </div>
      {error && (
        <p className="note note--warning" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
