import { Pencil, Undo2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChapterSummary, Character, WorldDetail } from "../../api/types";
import { IconButton } from "../../components/IconButton";
import { portraitOf, smallPicture } from "../../shared/pictures";
import type { Picture } from "../reader/PictureViewer";

type Actions = {
  /** Resolves to whether it worked. */
  onDraw: (id: string, looks: string) => Promise<boolean>;
  onPrevious: (id: string) => void;
  onPicture: (picture: Picture) => void;
};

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

export function PeoplePanel({
  world,
  chapter,
  latest,
  wanted,
  busy,
  drawing,
  canDraw,
  onClose,
  ...actions
}: {
  world: WorldDetail;
  chapter: ChapterSummary | null;
  /** Earlier chapters don't say what becomes of someone. */
  latest: boolean;
  /** The person or place to show first. */
  wanted?: string;
  busy: boolean;
  /** Whose portrait is being drawn. */
  drawing?: string;
  canDraw: boolean;
  onClose: () => void;
} & Actions) {
  const { here, others } = peopleAt(world, chapter);
  const places = Object.values(world.state.locations);
  const root = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  // On a phone the panel covers the page.
  useEffect(() => heading.current!.focus({ preventScroll: true }), []);
  useEffect(() => {
    const names = root.current!.querySelectorAll("h3, dt");
    [...names]
      .find((name) => name.textContent === wanted)
      ?.scrollIntoView?.({ block: "center" });
  }, [wanted]);
  const cards = (people: Character[]) =>
    people.map((item) => (
      <PersonCard
        key={item.id}
        person={item}
        slug={world.config.slug}
        status={latest}
        busy={busy}
        drawing={item.id === drawing}
        canDraw={canDraw}
        {...actions}
      />
    ));
  return (
    <aside ref={root} className="people" aria-label="People">
      <header>
        <h2 ref={heading} tabIndex={-1}>
          People
        </h2>
        <IconButton icon={X} label="Close people" onClick={onClose} />
      </header>
      {cards(here)}
      {!!here.length && !!others.length && <h3>Not in this chapter</h3>}
      {cards(others)}
      {!here.length && !others.length && <p>Nobody has appeared yet.</p>}
      {!!places.length && (
        <>
          <h2>Places</h2>
          <dl>
            {places.map((place) => (
              <div key={place.id}>
                <dt>{place.name}</dt>
                {place.description && <dd>{place.description}</dd>}
              </div>
            ))}
          </dl>
        </>
      )}
    </aside>
  );
}

function PersonCard({
  person,
  slug,
  status,
  busy,
  drawing,
  canDraw,
  onDraw,
  onPrevious,
  onPicture,
}: {
  person: Character;
  slug: string;
  status: boolean;
  busy: boolean;
  drawing: boolean;
  canDraw: boolean;
} & Actions) {
  const [looks, setLooks] = useState<string | null>(null);
  const portrait = person.portrait && portraitOf(slug, person.portrait);
  const editing = looks !== null;

  return (
    <article
      className={`person ${editing ? "person--editing" : ""}`}
      aria-busy={drawing}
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
        <h3>{person.name}</h3>
        {person.description && <p>{person.description}</p>}
        {status && person.status && <p>{person.status}</p>}
        {!editing && canDraw && (
          <div className="person__actions">
            <button
              type="button"
              className="text-button"
              disabled={busy}
              aria-label={`${portrait ? "New portrait" : "Draw portrait"} of ${person.name}`}
              onClick={() => setLooks(person.looks ?? "")}
            >
              <Pencil />
              {portrait ? "New portrait" : "Draw portrait"}
            </button>
            {person.previous_portrait && (
              <IconButton
                icon={Undo2}
                label={`Previous portrait of ${person.name}`}
                disabled={busy}
                onClick={() => onPrevious(person.id)}
              />
            )}
          </div>
        )}
      </div>
      {editing && (
        <form
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            event.stopPropagation();
            if (!drawing) setLooks(null);
          }}
          onSubmit={async (event) => {
            event.preventDefault();
            if (await onDraw(person.id, looks)) setLooks(null);
          }}
        >
          <label>
            Looks
            <textarea
              autoFocus
              required
              rows={5}
              maxLength={2000}
              value={looks}
              disabled={drawing}
              onChange={(event) => setLooks(event.target.value)}
            />
          </label>
          <div className="person__actions">
            <button type="submit" className="button" disabled={busy}>
              {drawing ? "Drawing" : "Draw"}
            </button>
            <button
              type="button"
              className="button button--quiet"
              disabled={drawing}
              onClick={() => setLooks(null)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </article>
  );
}
