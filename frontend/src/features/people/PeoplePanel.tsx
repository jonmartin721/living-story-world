import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import type {
  ChapterSummary,
  Character,
  Correction,
  EntryKind,
  Place,
  WorldDetail,
} from "../../api/types";
import { IconButton } from "../../components/IconButton";
import type { Picture } from "../reader/PictureViewer";
import {
  CorrectionForm,
  EditableHeading,
  OtherNames,
  TextForm,
  useForms,
} from "./CorrectionForm";
import { PersonCard } from "./PersonCard";

/** The people of a chapter, then everyone who has appeared up to it. */
function peopleAt(world: WorldDetail, chapter: ChapterSummary | null) {
  const everyone = Object.values(world.state.characters);
  if (!chapter) return { here: [], others: everyone };
  const namesIn = (chapters: ChapterSummary[]) =>
    new Set(chapters.flatMap((item) => item.characters_in_scene));
  const known = namesIn(world.chapters);
  const soFar = namesIn(
    world.chapters.filter((item) => item.number <= chapter.number),
  );
  const here = new Set(chapter.characters_in_scene);
  return {
    here: everyone.filter(({ name }) => here.has(name)),
    others: everyone.filter(
      ({ name }) => !here.has(name) && (soFar.has(name) || !known.has(name)),
    ),
  };
}

/** The people, the places and what happens in a chapter, as the next chapters are told about them. */
export function PeoplePanel({
  world,
  chapter,
  latest,
  wanted,
  busy,
  drawing,
  canDraw,
  onDraw,
  onPrevious,
  onPicture,
  onCorrect,
  onJoin,
  onForget,
  onSummary,
  onClose,
}: {
  world: WorldDetail;
  chapter: ChapterSummary | null;
  /** Earlier chapters don't say what becomes of someone. */
  latest: boolean;
  /** The person or place to show first, as in "locations/mill". */
  wanted?: string;
  busy: boolean;
  /** Whose portrait is being drawn. */
  drawing?: string;
  canDraw: boolean;
  /** These resolve to whether it worked. */
  onDraw: (id: string, looks: string) => Promise<boolean>;
  onCorrect: (
    kind: EntryKind,
    id: string,
    changes: Correction,
  ) => Promise<boolean>;
  onJoin: (
    kind: EntryKind,
    id: string,
    into: string,
    changes: Correction,
  ) => Promise<boolean>;
  onForget: (kind: EntryKind, id: string) => Promise<boolean>;
  onSummary: (chapter: number, summary: string) => Promise<boolean>;
  onPrevious: (id: string) => void;
  onPicture: (picture: Picture) => void;
  onClose: () => void;
}) {
  const { here, others } = peopleAt(world, chapter);
  const everyone = Object.values(world.state.characters).map((person) => ({
    id: person.id,
    name: person.name,
    later: !here.includes(person) && !others.includes(person),
  }));
  const places = Object.values(world.state.locations);
  const root = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const focusHeading = () => heading.current?.focus({ preventScroll: true });
  // On a phone the panel covers the page.
  useEffect(focusHeading, []);
  useEffect(() => {
    const cards = root.current!.querySelectorAll<HTMLElement>("[data-entry]");
    [...cards]
      .find((card) => card.dataset.entry === wanted)
      ?.scrollIntoView?.({ block: "start" });
  }, [wanted]);
  /** For the card of a person or place, which is gone once it's joined or deleted. */
  const corrections = (kind: EntryKind, id: string) => ({
    onSave: (changes: Correction) => onCorrect(kind, id, changes),
    onJoin: async (into: string, changes: Correction) => {
      const joined = await onJoin(kind, id, into, changes);
      if (joined) focusHeading();
      return joined;
    },
    onForget: async () => {
      if (await onForget(kind, id)) focusHeading();
    },
  });
  const card = (item: Character) => (
    <PersonCard
      key={item.id}
      person={item}
      others={everyone.filter(({ id }) => id !== item.id)}
      slug={world.config.slug}
      status={latest}
      busy={busy}
      drawing={item.id === drawing}
      canDraw={canDraw}
      onDraw={(looks) => onDraw(item.id, looks)}
      onPrevious={() => onPrevious(item.id)}
      onPicture={onPicture}
      {...corrections("characters", item.id)}
    />
  );
  return (
    <aside ref={root} className="people" aria-label="People">
      <header>
        <h2 ref={heading} tabIndex={-1}>
          People
        </h2>
        <IconButton icon={X} label="Close people" onClick={onClose} />
      </header>
      {/* One list, so that a form stays open when its person moves to the other part. */}
      {[
        ...here.map(card),
        !!here.length && !!others.length && <h3 key="">Not in this chapter</h3>,
        ...others.map(card),
      ]}
      {!here.length && !others.length && <p>Nobody has appeared yet.</p>}
      {!!places.length && (
        <section>
          <h2>Places</h2>
          {places.map((place) => (
            <PlaceCard
              key={place.id}
              place={place}
              others={places.filter((other) => other !== place)}
              busy={busy}
              {...corrections("locations", place.id)}
            />
          ))}
        </section>
      )}
      {chapter && (
        <Summary
          key={chapter.number}
          chapter={chapter}
          busy={busy}
          onSave={(summary) => onSummary(chapter.number, summary)}
        />
      )}
    </aside>
  );
}

function PlaceCard({
  place,
  others,
  busy,
  onSave,
  onJoin,
  onForget,
}: {
  place: Place;
  others: Place[];
  busy: boolean;
  onSave: (changes: Correction) => Promise<boolean>;
  onJoin: (into: string, changes: Correction) => Promise<boolean>;
  onForget: () => void;
}) {
  const form = useForms<"details">();
  return (
    <article className="person" data-entry={`locations/${place.id}`}>
      <div>
        <EditableHeading
          label={`Edit ${place.name}`}
          busy={busy}
          {...form.opens("details")}
        >
          <h3>{place.name}</h3>
        </EditableHeading>
        {!form.open && (
          <>
            <OtherNames entry={place} />
            {place.description && <p>{place.description}</p>}
          </>
        )}
      </div>
      {form.open && (
        <CorrectionForm
          what="place"
          labels={{ description: "Description" }}
          entry={place}
          others={others}
          busy={busy}
          onSave={onSave}
          onJoin={onJoin}
          onForget={onForget}
          {...form.props}
        />
      )}
      {form.confirmation}
    </article>
  );
}

function Summary({
  chapter,
  busy,
  onSave,
}: {
  chapter: ChapterSummary;
  busy: boolean;
  onSave: (summary: string) => Promise<boolean>;
}) {
  const form = useForms<"details">();
  const title = `Summary of chapter ${chapter.number}`;
  return (
    <section className="person">
      <div>
        <EditableHeading
          label={`Edit the summary of chapter ${chapter.number}`}
          busy={busy}
          {...form.opens("details")}
        >
          <h2>{title}</h2>
        </EditableHeading>
        {!form.open && <p>{chapter.summary || "None yet"}</p>}
      </div>
      {form.open && (
        <TextForm
          label={<span className="visually-hidden">{title}</span>}
          saved={chapter.summary ?? ""}
          maxLength={10000}
          action="Save"
          busy={busy}
          onSubmit={onSave}
          {...form.props}
        />
      )}
      {form.confirmation}
    </section>
  );
}
