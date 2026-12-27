import { Pencil, Trash2 } from "lucide-react";
import {
  Fragment,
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
import { fold } from "../../shared/text";

/** What every form of a card gets from useForms. */
type FormProps = {
  onDirty: (dirty: boolean) => void;
  /** Asks first if there are changes. */
  onClose: () => void;
  onSaved: () => void;
};

/** Which form of a card is open. Its button gets the focus back when it closes. */
export function useForms<Form extends string>() {
  const [open, setOpen] = useState<Form | null>(null);
  const [dirty, setDirty] = useState(false);
  const { leave, confirmation } = useUnsavedChanges(dirty);
  const button = useRef<HTMLButtonElement>(null);
  const show = (form: Form | null) => {
    setDirty(false);
    setOpen(form);
  };
  useEffect(() => {
    if (!open) button.current?.focus({ preventScroll: true });
  }, [open]);
  return {
    open,
    confirmation,
    /** For the form that is open. */
    props: {
      onDirty: setDirty,
      onClose: () => leave(() => show(null)),
      onSaved: () => show(null),
    } satisfies FormProps,
    /** For the button that opens a form. */
    opens: (form: Form) => ({
      "aria-expanded": open === form,
      onClick: ({ currentTarget }: MouseEvent<HTMLButtonElement>) =>
        leave(() => {
          button.current = currentTarget;
          show(open === form ? null : form);
        }),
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

/** Lets a form save once at a time, and says whether it has changes to lose. */
function useSaving(
  dirty: boolean,
  { onDirty, onSaved }: Pick<FormProps, "onDirty" | "onSaved">,
) {
  const [saving, setSaving] = useState(false);
  // Also while it saves, because that can fail.
  useEffect(() => onDirty(dirty), [dirty]);
  return {
    saving,
    /** Closes the form if it worked. */
    save: async (run: () => Promise<boolean>) => {
      if (saving) return;
      setSaving(true);
      const saved = await run();
      setSaving(false);
      if (saved) onSaved();
    },
  };
}

/** What a field has by now, if another page changed it while it was edited here. */
function ChangedMeanwhile({
  before = "",
  now = "",
  typed,
}: Partial<Record<"before" | "now" | "typed", string | null>>) {
  if (typed == null || (now ?? "") === (before ?? "") || typed === now)
    return null;
  return (
    <p className="note" role="status">
      {now ? `Changed somewhere else to: ${now}` : "Emptied somewhere else"}
    </p>
  );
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
  ...form
}: FormProps & {
  label: ReactNode;
  saved: string;
  maxLength: number;
  action: string;
  busy: boolean;
  /** The text is being used, so it has to stay. */
  working?: boolean;
  /** Resolves to whether it worked. */
  onSubmit: (text: string) => Promise<boolean>;
}) {
  const [before] = useState(saved);
  const [typed, setTyped] = useState<string>();
  const text = typed ?? saved;
  const { saving, save } = useSaving(text !== saved && !working, form);
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        // The same key would close the question that may come next.
        event.preventDefault();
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
          readOnly={saving}
          disabled={working}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      <ChangedMeanwhile before={before} now={saved} typed={typed} />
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
    </form>
  );
}

/** Names that the app takes for the same one: capitals, order and articles don't count. */
function plain(name: string) {
  const words = fold(name.normalize("NFC")).match(/[\p{L}\p{N}_]+/gu);
  const shown = [...new Set(words)]
    .filter((word) => !["a", "an", "the"].includes(word))
    .sort()
    .join(" ");
  return shown || fold(name.trim());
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
  ...form
}: FormProps & {
  what: "person" | "place";
  /** The fields besides the name. */
  labels: Partial<Record<Field, string>>;
  entry: { name: string } & Partial<Record<Field, string | null>>;
  /** Everyone or every place else. Someone who only appears later can't be joined yet. */
  others: { id: string; name: string; later?: boolean }[];
  /** What else is deleted along with it. */
  loses?: string;
  busy: boolean;
  /** Gets what has changed. Resolves to whether it worked. */
  onSave: (changes: Correction) => Promise<boolean>;
  /** Makes it one with another, which keeps its details. Gets what else has changed. */
  onJoin: (into: string, changes: Correction) => Promise<boolean>;
  onForget: () => void;
}) {
  const [before] = useState(entry);
  const [typed, setTyped] = useState<Correction>({});
  const [asking, setAsking] = useState<"join" | "delete" | null>(null);
  const changes: Correction = Object.fromEntries(
    Object.entries(typed).filter(
      ([key, value]) => value !== (entry[key as Field] ?? ""),
    ),
  );
  const changed = !!Object.keys(changes).length;
  const { saving, save } = useSaving(changed, form);
  const name = (changes.name ?? entry.name).trim();
  const renamed = !!name && name !== entry.name;
  const taken =
    renamed && others.find((other) => plain(other.name) === plain(name));
  const canJoin = taken && !taken.later;
  const field = (key: Field) => ({
    value: typed[key] ?? entry[key] ?? "",
    readOnly: saving,
    onChange: (event: { target: { value: string } }) =>
      setTyped({ ...typed, [key]: event.target.value }),
  });
  return (
    <form
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        event.preventDefault();
        onClose();
      }}
      onSubmit={(event) => {
        event.preventDefault();
        if (taken) {
          if (canJoin) setAsking("join");
        }
        else if (changed) void save(() => onSave(changes));
        else onClose();
      }}
    >
      <label>
        Name
        <input autoFocus required maxLength={200} {...field("name")} />
      </label>
      <ChangedMeanwhile
        before={before.name}
        now={entry.name}
        typed={typed.name}
      />
      {(Object.keys(labels) as Field[]).map((key) => (
        <Fragment key={key}>
          <label>
            {labels[key]}
            <textarea rows={2} maxLength={2000} {...field(key)} />
          </label>
          <ChangedMeanwhile
            before={before[key]}
            now={entry[key]}
            typed={typed[key]}
          />
        </Fragment>
      ))}
      <p className="note" role="status">
        {canJoin
          ? `${taken.name} already exists. Join them into one ${what}?`
          : taken
            ? "This name is taken. Choose another one."
            : renamed && "Everything written so far keeps the old name."}
      </p>
      <div className="person__actions">
        <button
          type="submit"
          className="button"
          disabled={(busy && !saving) || (!!taken && !canJoin)}
        >
          {canJoin ? "Join" : "Save"}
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
      {asking === "join" && taken && (
        <Confirmation
          title={`Join ${entry.name} and ${taken.name}?`}
          action="Join"
          onClose={() => setAsking(null)}
          onConfirm={() => {
            const { name: _, ...details } = changes;
            void save(() => onJoin(taken.id, details));
          }}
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
