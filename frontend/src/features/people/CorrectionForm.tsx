import { Pencil, Trash2 } from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type MouseEvent,
  type ReactNode,
} from "react";
import type { Correction } from "../../api/types";
import { Confirmation } from "../../components/Dialog";
import { IconButton } from "../../components/IconButton";
import { useUnsavedChanges } from "../../hooks/useUnsavedChanges";

/** Which form of a card is open. Its button gets the focus back when it closes. */
export function useForms<Form extends string>() {
  const [open, setOpen] = useState<Form | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) button.current?.focus({ preventScroll: true });
  }, [open]);
  return {
    open,
    close: () => setOpen(null),
    /** For the button that opens a form. */
    opens: (form: Form) => ({
      "aria-expanded": open === form,
      onClick: (event: MouseEvent<HTMLButtonElement>) => {
        button.current = event.currentTarget;
        setOpen(open === form ? null : form);
      },
    }),
  };
}

export function EditableHeading({
  children,
  label,
  busy,
  ...opens
}: {
  children: ReactNode;
  label: string;
  busy: boolean;
} & ReturnType<ReturnType<typeof useForms<"details">>["opens"]>) {
  return (
    <div className="person__name">
      {children}
      <IconButton icon={Pencil} label={label} disabled={busy} {...opens} />
    </div>
  );
}

/** Lets a form save once at a time, and asks before it is left with changes. */
function useSaving(dirty: boolean, onClose: () => void) {
  const [saving, setSaving] = useState(false);
  const { confirmation } = useUnsavedChanges(dirty && !saving, onClose);
  return {
    saving,
    confirmation,
    /** Closes the form if it worked. */
    save: async (run: () => Promise<boolean>) => {
      if (saving) return;
      setSaving(true);
      const saved = await run();
      setSaving(false);
      if (saved) onClose();
    },
  };
}

/** The names of someone in what was written before their name was changed. */
export function OtherNames({
  entry,
}: {
  entry: { name: string; other_names?: string[] };
}) {
  const others = entry.other_names?.filter((name) => name !== entry.name);
  return !!others?.length && <p>Also called {others.join(", ")}</p>;
}

/** Changes a single text. */
export function TextForm({
  label,
  saved,
  maxLength,
  action,
  busy,
  working = false,
  onSubmit,
  onClose,
}: {
  label: ReactNode;
  saved: string;
  maxLength: number;
  action: string;
  busy: boolean;
  /** The text is being used, so it has to stay. */
  working?: boolean;
  /** Resolves to whether it worked. */
  onSubmit: (text: string) => Promise<boolean>;
  onClose: () => void;
}) {
  const [text, setText] = useState(saved);
  const { saving, save, confirmation } = useSaving(
    text !== saved && !working,
    onClose,
  );
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        if (!working) onClose();
      }}
      onSubmit={(event) => {
        event.preventDefault();
        void save(() => onSubmit(text));
      }}
    >
      <label>
        {label}
        <textarea
          autoFocus
          required
          rows={5}
          maxLength={maxLength}
          value={text}
          disabled={working}
          onChange={(event) => setText(event.target.value)}
        />
      </label>
      <div className="person__actions">
        <button type="submit" className="button" disabled={busy && !saving}>
          {action}
        </button>
        <button
          type="button"
          className="button button--quiet"
          disabled={working}
          onClick={onClose}
        >
          Cancel
        </button>
      </div>
      {confirmation}
    </form>
  );
}

/** Names that the app takes for the same one: capitals, order and articles don't count. */
function plain(name: string) {
  const words = name
    .normalize("NFC")
    .toLowerCase()
    .match(/[\p{L}\p{N}_]+/gu);
  const shown = [...new Set(words)]
    .filter((word) => !["a", "an", "the"].includes(word))
    .sort()
    .join(" ");
  return shown || name.trim().toLowerCase();
}

type Field = keyof Correction;

/** Corrects what the story remembers about a person or place. */
export function CorrectionForm({
  what,
  labels,
  entry,
  others,
  loses,
  busy,
  onSave,
  onJoin,
  onForget,
  onClose,
}: {
  what: "person" | "place";
  /** The fields besides the name. */
  labels: Partial<Record<Field, string>>;
  entry: { name: string } & Partial<Record<Field, string | null>>;
  /** Everyone or every place else. */
  others: { id: string; name: string }[];
  /** What else is deleted along with it. */
  loses?: string;
  busy: boolean;
  /** Gets what has changed. Resolves to whether it worked. */
  onSave: (changes: Correction) => Promise<boolean>;
  /** Makes it one with another, which keeps its details. Resolves to whether it worked. */
  onJoin: (into: string) => Promise<boolean>;
  onForget: () => void;
  onClose: () => void;
}) {
  const [typed, setTyped] = useState<Correction>({});
  const [asking, setAsking] = useState<"join" | "delete" | null>(null);
  const changes: Correction = Object.fromEntries(
    Object.entries(typed).filter(
      ([key, value]) => value !== (entry[key as Field] ?? ""),
    ),
  );
  const changed = !!Object.keys(changes).length;
  const { saving, save, confirmation } = useSaving(changed, onClose);
  const name = (changes.name ?? entry.name).trim();
  const renamed = !!name && name !== entry.name;
  const taken =
    renamed && others.find((other) => plain(other.name) === plain(name));
  const field = (key: Field) => ({
    value: typed[key] ?? entry[key] ?? "",
    onChange: (event: { target: { value: string } }) =>
      setTyped({ ...typed, [key]: event.target.value }),
  });
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        onClose();
      }}
      onSubmit={(event) => {
        event.preventDefault();
        if (taken) setAsking("join");
        else if (changed) void save(() => onSave(changes));
        else onClose();
      }}
    >
      <label>
        Name
        <input autoFocus required maxLength={200} {...field("name")} />
      </label>
      {(Object.keys(labels) as Field[]).map((key) => (
        <label key={key}>
          {labels[key]}
          <textarea rows={2} maxLength={2000} {...field(key)} />
        </label>
      ))}
      <p className="note" role="status">
        {taken
          ? `${taken.name} already exists. Join them into one ${what}?`
          : renamed && "Everything written so far keeps the old name."}
      </p>
      <div className="person__actions">
        <button type="submit" className="button" disabled={busy && !saving}>
          {taken ? "Join" : "Save"}
        </button>
        <button
          type="button"
          className="button button--quiet"
          onClick={onClose}
        >
          Cancel
        </button>
        <span className="grow" />
        <IconButton
          icon={Trash2}
          label={`Delete ${entry.name}`}
          disabled={busy}
          onClick={() => setAsking("delete")}
        />
      </div>
      {confirmation}
      {asking === "join" && taken && (
        <Confirmation
          title={`Join ${entry.name} and ${taken.name}?`}
          action="Join"
          onClose={() => setAsking(null)}
          onConfirm={() =>
            void save(async () => {
              const { name: _, ...details } = changes;
              const ready =
                !Object.keys(details).length || (await onSave(details));
              return ready && (await onJoin(taken.id));
            })
          }
        >
          What {taken.name} has is kept, and what is missing comes from{" "}
          {entry.name}. This can't be undone.
        </Confirmation>
      )}
      {asking === "delete" && (
        <Confirmation
          title={`Delete ${entry.name}?`}
          action="Delete"
          onClose={() => setAsking(null)}
          onConfirm={onForget}
        >
          {loses} The text of the chapters stays the same.
        </Confirmation>
      )}
    </form>
  );
}
