import { BookOpen, MapPin, Search, TextSearch, User } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { api } from "../../api/client";
import type { SearchHit, WorldSummary } from "../../api/types";
import { Modal } from "../../components/Dialog";
import { smallPicture } from "../../shared/pictures";
import { findWords } from "./findWords";

const icons = {
  world: BookOpen,
  chapter: BookOpen,
  person: User,
  place: MapPin,
  text: TextSearch,
};

const kinds: Partial<Record<SearchHit["kind"], string>> = {
  person: "Person",
  place: "Place",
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
  const [found, setFound] = useState<{
    words: string;
    hits: SearchHit[];
  } | null>(null);
  // Enter was pressed before there was an answer.
  const hurry = useRef(false);
  const [error, setError] = useState("");
  const [active, setActive] = useState(0);
  const id = useId();
  const words = wanted.trim();
  const hits = words ? (found?.hits ?? []) : worlds.slice(0, 8).map(asHit);
  // What was found before stays until there is an answer for the new words.
  const shown = words && found ? found.words : words;
  const open = (hit?: SearchHit) => hit && onOpen(hit, shown);

  useEffect(() => {
    hurry.current = false;
    if (!words) {
      setFound(null);
      return;
    }
    let old = false;
    const timer = setTimeout(async () => {
      try {
        const next = await api.search(words);
        if (old) return;
        setFound({ words, hits: next });
        setError("");
        setActive(0);
        if (hurry.current && next.length) onOpen(next[0], words);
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
            else if (event.key === "Enter") {
              if (shown === words && (found || !words)) open(hits[active]);
              else hurry.current = true;
            }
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
        !hits.length && (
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
              key={`${hit.kind} ${hit.slug} ${hit.chapter} ${hit.id ?? hit.name}`}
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
                  <Found text={hit.name} words={shown} />
                </span>
                {kinds[hit.kind] && (
                  <span className="visually-hidden">{kinds[hit.kind]}</span>
                )}
                {hit.passage && (
                  <small>
                    <Found text={hit.passage} words={shown} />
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
  const start = words ? findWords(text, words) : -1;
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
