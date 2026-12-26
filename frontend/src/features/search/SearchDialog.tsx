import { BookOpen, MapPin, Search, TextSearch, User } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api } from "../../api/client";
import type { SearchHit, WorldSummary } from "../../api/types";
import { Modal } from "../../components/Dialog";
import { smallPicture } from "../../shared/pictures";

const icons = {
  world: BookOpen,
  chapter: BookOpen,
  person: User,
  place: MapPin,
  text: TextSearch,
};

const asHit = (world: WorldSummary): SearchHit => ({
  kind: "world",
  slug: world.slug,
  world: world.title,
  name: world.title,
  picture: world.cover,
});

/** Finds worlds, chapters, people, places and passages. */
export function SearchDialog({
  worlds,
  onOpen,
  onClose,
}: {
  /** Shown until something is typed. */
  worlds: WorldSummary[];
  onOpen: (hit: SearchHit, wanted: string) => void;
  onClose: () => void;
}) {
  const [wanted, setWanted] = useState("");
  const [found, setFound] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState("");
  const [active, setActive] = useState(0);
  const id = useId();
  const words = wanted.trim();
  const hits = words ? (found ?? []) : worlds.slice(0, 8).map(asHit);

  useEffect(() => {
    if (!words) {
      setFound(null);
      return;
    }
    let old = false;
    const timer = setTimeout(async () => {
      try {
        const next = await api.search(words);
        if (old) return;
        setFound(next);
        setError("");
        setActive(0);
      } catch (reason) {
        if (!old) setError((reason as Error).message);
      }
    }, 120);
    return () => {
      old = true;
      clearTimeout(timer);
    };
  }, [words]);

  useEffect(() => {
    document
      .getElementById(`${id}-${active}`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [active, id]);

  const move = (by: number) =>
    hits.length && setActive((active + by + hits.length) % hits.length);
  const open = (hit?: SearchHit) => hit && onOpen(hit, words);

  return (
    <Modal className="search" aria-label="Search" onClose={onClose}>
      <label className="search__field">
        <Search />
        <input
          autoFocus
          role="combobox"
          aria-label="Search all worlds"
          aria-expanded={!!hits.length}
          aria-controls={id}
          aria-activedescendant={hits.length ? `${id}-${active}` : undefined}
          placeholder="Search all worlds"
          autoComplete="off"
          maxLength={200}
          value={wanted}
          onChange={(event) => {
            setWanted(event.target.value);
            setActive(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") move(1);
            else if (event.key === "ArrowUp") move(-1);
            else if (event.key === "Enter") open(hits[active]);
            else return;
            event.preventDefault();
          }}
        />
      </label>
      {error ? (
        <p className="search__note" role="alert">
          {error}
        </p>
      ) : (
        words &&
        found &&
        !found.length && (
          <p className="search__note" role="status">
            Nothing found
          </p>
        )
      )}
      <ul id={id} role="listbox" aria-label="Results">
        {hits.map((hit, index) => {
          const Icon = icons[hit.kind];
          return (
            <li
              key={`${hit.kind} ${hit.slug} ${hit.chapter} ${hit.name}`}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === active}
              onPointerMove={() => setActive(index)}
              onClick={() => open(hit)}
            >
              {hit.picture ? (
                <img src={smallPicture(hit.picture)} alt="" />
              ) : (
                <span className="search__icon">
                  <Icon />
                </span>
              )}
              <span className="search__text">
                <span>
                  <Found text={hit.name} words={words} />
                </span>
                {hit.passage && (
                  <small>
                    <Found text={hit.passage} words={words} />
                  </small>
                )}
              </span>
              {hit.kind !== "world" && <small>{hit.world}</small>}
            </li>
          );
        })}
      </ul>
    </Modal>
  );
}

/** Text with the words that were searched for marked. */
function Found({ text, words }: { text: string; words: string }) {
  const start = words ? text.toLowerCase().indexOf(words.toLowerCase()) : -1;
  if (start < 0) return text;
  const end = start + words.length;
  return (
    <>
      {text.slice(0, start)}
      <mark>{text.slice(start, end)}</mark>
      {text.slice(end)}
    </>
  );
}
