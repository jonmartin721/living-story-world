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
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        if (!working) onClose();
      }}
      onSubmit={async (event) => {
        event.preventDefault();
        if (await onSubmit(text)) onClose();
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
        <button type="submit" className="button" disabled={busy}>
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
    </form>
  );
}

/** Names that the app takes for the same one: capitals, order and articles don't count. */
function plain(name: string) {
  const words = name
    .normalize("NFC")
    .toLowerCase()
    .match(/[\p{L}\p{N}_]+/gu);
  return [...new Set(words)]
    .filter((word) => !["a", "an", "the"].includes(word))
    .sort()
    .join(" ");
}

type Field = Exclude<keyof Correction, "join">;

/** Corrects what the story remembers about a person or place. */
export function CorrectionForm({
  what,
  labels,
  entry,
  others,
  loses,
  busy,
  onSave,
  onForget,
  onClose,
}: {
  what: "person" | "place";
  /** The fields besides the name. */
  labels: Partial<Record<Field, string>>;
  entry: { name: string } & Partial<Record<Field, string | null>>;
  /** Everyone or every place else. */
  others: { name: string }[];
  /** What else is deleted along with it. */
  loses?: string;
  busy: boolean;
  /** Gets what has changed. Resolves to whether it worked. */
  onSave: (changes: Correction) => Promise<boolean>;
  onForget: () => void;
  onClose: () => void;
}) {
  const [changes, setChanges] = useState<Correction>({});
  const [deleting, setDeleting] = useState(false);
  const name = (changes.name ?? entry.name).trim();
  const renamed = !!name && name !== entry.name;
  const taken =
    renamed && others.find((other) => plain(other.name) === plain(name));
  const field = (key: Field) => ({
    value: changes[key] ?? entry[key] ?? "",
    onChange: (event: { target: { value: string } }) =>
      setChanges({ ...changes, [key]: event.target.value }),
  });
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        onClose();
      }}
      onSubmit={async (event) => {
        event.preventDefault();
        const saved =
          !Object.keys(changes).length ||
          (await onSave(taken ? { ...changes, join: true } : changes));
        if (saved) onClose();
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
          : renamed && "The text of the chapters keeps the old name."}
      </p>
      <div className="person__actions">
        <button type="submit" className="button" disabled={busy}>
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
          onClick={() => setDeleting(true)}
        />
      </div>
      {deleting && (
        <Confirmation
          title={`Delete ${entry.name}?`}
          action="Delete"
          onClose={() => setDeleting(false)}
          onConfirm={onForget}
        >
          {loses} The text of the chapters stays the same.
        </Confirmation>
      )}
    </form>
  );
}
