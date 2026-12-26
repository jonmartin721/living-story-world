import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
} from "react";
import type { SettingsUpdateRequest } from "../../api/types";
import type { Connection } from "./connections";

export type SaveSettings = (change: SettingsUpdateRequest) => Promise<void>;

/** Text that is saved when its field is left. */
export function useTyped(value: string, onSave: (value: string) => void) {
  const [typed, setTyped] = useState(value);
  useEffect(() => setTyped(value), [value]);
  const save = () => {
    if (typed !== value) onSave(typed);
  };
  // The page can be left without leaving the field, with the browser's Back button.
  const latest = useRef(save);
  latest.current = save;
  useEffect(() => () => latest.current(), []);
  return {
    value: typed,
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setTyped(event.target.value),
    onBlur: save,
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key === "Enter" && event.currentTarget.tagName === "INPUT")
        save();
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
  const typed = useTyped(value, (address) => void tryAddress(address.trim()));

  return (
    <div className="field">
      <label>
        {label}
        <span className="field__row">
          <input type="url" spellCheck={false} disabled={checking} {...typed} />
          <button
            type="button"
            className="button button--quiet"
            disabled={checking}
            onClick={() => void tryAddress(typed.value.trim())}
          >
            {checking ? "Checking" : "Check"}
          </button>
        </span>
      </label>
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
type SaveAddress = (address: string) => Promise<void>;

export function KeyField({
  connection,
  saved,
  onSave,
}: {
  connection: Connection;
  saved: boolean;
  onSave: SaveSettings;
}) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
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
      <label>
        {connection.name} API key
        <span className="field__row">
          <input
            type="password"
            autoComplete="new-password"
            spellCheck={false}
            maxLength={200}
            placeholder={saved ? "Saved. Paste another to replace it" : ""}
            value={key}
            onChange={(event) => setKey(event.target.value)}
          />
          <button
            type="submit"
            className="button button--quiet"
            disabled={!key.trim()}
          >
            Save key
          </button>
        </span>
      </label>
      {error && (
        <p className="note note--warning" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
