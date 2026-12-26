import { useState } from "react";
import type { Character, WorldDetail } from "../../api/types";

function PersonCard({
  person,
  slug,
  onDraw,
}: {
  person: Character;
  slug: string;
  onDraw?: (id: string, looks: string) => Promise<void>;
}) {
  const [looks, setLooks] = useState<string | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [error, setError] = useState("");
  return (
    <article className="lore-person">
      {person.portrait && (
        <img
          className="lore-person__portrait"
          src={`/worlds/${slug}/media/portraits/${person.portrait}`}
          alt={`Portrait of ${person.name}`}
        />
      )}
      <h4>{person.name}</h4>
      {person.description && <p>{person.description}</p>}
      {person.status && <p className="lore-status">{person.status}</p>}
      {looks !== null ? (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            setDrawing(true);
            setError("");
            try {
              await onDraw?.(person.id, looks);
              setLooks(null);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setDrawing(false);
            }
          }}
        >
          <label>
            Looks
            <textarea
              autoFocus
              required
              rows={5}
              maxLength={500}
              value={looks}
              disabled={drawing}
              onChange={(event) => setLooks(event.target.value)}
            />
          </label>
          {error && (
            <div role="alert" className="inline-error">
              {error}
            </div>
          )}
          <div className="lore-person__actions">
            <button
              type="submit"
              className="button"
              disabled={drawing || !onDraw}
              aria-busy={drawing}
            >
              {drawing ? "Drawing..." : "Draw portrait"}
            </button>
            <button
              type="button"
              className="button button--ghost"
              disabled={drawing}
              onClick={() => {
                setLooks(null);
                setError("");
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        onDraw && (
          <button
            type="button"
            className="text-button"
            aria-label={`${person.portrait ? "Change" : "Draw"} portrait of ${person.name}`}
            onClick={() => setLooks(person.looks ?? "")}
          >
            {person.portrait ? "Change portrait" : "Draw portrait"}
          </button>
        )
      )}
    </article>
  );
}

export function LorePanel({
  world,
  onDraw,
}: {
  world: WorldDetail;
  /** Left out while portraits cannot be drawn */
  onDraw?: (id: string, looks: string) => Promise<void>;
}) {
  const people = Object.values(world.state.characters);
  const places = Object.values(world.state.locations);
  return (
    <div className="lore-content">
      <p className="lore-intro">{world.config.theme}</p>
      <section>
        <h3 className="eyebrow">Characters</h3>
        {people.length ? (
          people.map((person) => (
            <PersonCard
              key={person.id}
              person={person}
              slug={world.config.slug}
              onDraw={onDraw}
            />
          ))
        ) : (
          <p className="muted">No characters yet.</p>
        )}
      </section>
      <section>
        <h3 className="eyebrow">Places</h3>
        {places.length ? (
          places.map((place) => (
            <article key={place.id}>
              <h4>{place.name}</h4>
              {place.description && <p>{place.description}</p>}
            </article>
          ))
        ) : (
          <p className="muted">No places yet.</p>
        )}
      </section>
      {world.config.memory && (
        <section>
          <h3 className="eyebrow">World memory</h3>
          <p>{world.config.memory}</p>
        </section>
      )}
    </div>
  );
}
