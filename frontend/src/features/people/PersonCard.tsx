import { ImagePlus, Undo2 } from "lucide-react";
import type { Character, Correction } from "../../api/types";
import { IconButton } from "../../components/IconButton";
import { portraitOf, smallPicture } from "../../shared/pictures";
import type { Picture } from "../reader/PictureViewer";
import {
  CorrectionForm,
  EditableHeading,
  OtherNames,
  TextForm,
  useForms,
} from "./CorrectionForm";

export function PersonCard({
  person,
  others,
  slug,
  status,
  busy,
  drawing,
  canDraw,
  onDraw,
  onPrevious,
  onPicture,
  onSave,
  onJoin,
  onForget,
}: {
  person: Character;
  others: { id: string; name: string; later?: boolean }[];
  slug: string;
  /** Whether to say what became of them. */
  status: boolean;
  busy: boolean;
  drawing: boolean;
  canDraw: boolean;
  /** Resolves to whether it worked. */
  onDraw: (looks: string) => Promise<boolean>;
  onPrevious: () => void;
  onPicture: (picture: Picture) => void;
  onSave: (changes: Correction) => Promise<boolean>;
  onJoin: (into: string, changes: Correction) => Promise<boolean>;
  onForget: () => void;
}) {
  const form = useForms<"details" | "portrait">();
  const portrait = person.portrait && portraitOf(slug, person.portrait);
  const editing = form.open === "details";

  return (
    <article
      className="person"
      aria-busy={drawing}
      data-entry={`characters/${person.id}`}
    >
      {portrait && (
        <button
          type="button"
          className="person__portrait"
          aria-label={`Portrait of ${person.name}`}
          onClick={() =>
            onPicture({
              address: portrait,
              label: `Portrait of ${person.name}`,
            })
          }
        >
          <img src={smallPicture(portrait)} alt="" />
          {drawing && <i className="spinner" />}
        </button>
      )}
      <div>
        <EditableHeading
          label={`Edit ${person.name}`}
          busy={busy}
          {...form.opens("details")}
        >
          <h3>{person.name}</h3>
        </EditableHeading>
        {!editing && (
          <>
            <OtherNames entry={person} />
            {person.description && <p>{person.description}</p>}
            {status && person.status && <p>{person.status}</p>}
            {canDraw && (
              <div className="person__actions">
                <button
                  type="button"
                  className="text-button"
                  disabled={busy}
                  aria-label={`${portrait ? "New portrait" : "Draw portrait"} of ${person.name}`}
                  {...form.opens("portrait")}
                >
                  <ImagePlus />
                  {portrait ? "New portrait" : "Draw portrait"}
                </button>
                {person.previous_portrait && (
                  <IconButton
                    icon={Undo2}
                    label={`Previous portrait of ${person.name}`}
                    disabled={busy}
                    onClick={onPrevious}
                  />
                )}
              </div>
            )}
          </>
        )}
      </div>
      {editing && (
        <CorrectionForm
          what="person"
          labels={{
            description: "Who they are",
            looks: "Looks",
            ...(status && {
              status: person.last_seen
                ? `After chapter ${person.last_seen}`
                : "Now",
            }),
          }}
          entry={person}
          others={others}
          loses={person.portrait ? "Their portrait is deleted too." : undefined}
          busy={busy}
          onSave={onSave}
          onJoin={onJoin}
          onForget={onForget}
          {...form.props}
        />
      )}
      {form.open === "portrait" && (
        <TextForm
          label="Looks"
          saved={person.looks ?? ""}
          maxLength={2000}
          action={drawing ? "Drawing" : "Draw"}
          busy={busy}
          working={drawing}
          onSubmit={onDraw}
          {...form.props}
        />
      )}
      {form.confirmation}
    </article>
  );
}
