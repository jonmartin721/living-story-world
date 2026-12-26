import {
  ChevronDown,
  LayoutGrid,
  Pencil,
  Search,
  Settings,
  Share,
} from "lucide-react";
import { useEffect, useRef } from "react";
import type { ChapterSummary } from "../../api/types";
import { Link } from "../../components/Link";
import { Popover } from "../../components/Popover";
import { smallPicture } from "../../shared/pictures";

/** The title of the world, with its chapters and everything that can be done with it. */
export function ChapterMenu({
  slug,
  title,
  chapters,
  draft,
  number,
  onSearch,
  onExport,
}: {
  slug: string;
  title: string;
  chapters: ChapterSummary[];
  /** The chapter being written. It takes the place of the one it replaces. */
  draft: ChapterSummary | null;
  number?: number;
  onSearch: () => void;
  onExport: () => void;
}) {
  const all = draft
    ? [...chapters.filter((item) => item.number !== draft.number), draft]
    : chapters;
  const place = all.findIndex((item) => item.number === number) + 1;
  return (
    <Popover
      label={`${title}: chapters and more`}
      buttonClass="pill pill--title"
      className="chapters"
      button={
        <>
          <span className={place ? undefined : "keep"}>{title}</span>
          {!!place && (
            <small>
              {place} of {all.length}
            </small>
          )}
          <ChevronDown />
        </>
      }
    >
      {(close) => (
        <div className="menu">
          {!!all.length && (
            <ChapterList
              slug={slug}
              chapters={all}
              draft={draft}
              number={number}
              onOpen={close}
            />
          )}
          <Link to={{ page: "library" }} onClick={close}>
            <LayoutGrid />
            Library
          </Link>
          <button
            type="button"
            onClick={() => {
              close();
              onSearch();
            }}
          >
            <Search />
            Search
          </button>
          <Link to={{ page: "edit", slug }} onClick={close}>
            <Pencil />
            Edit world
          </Link>
          <button
            type="button"
            disabled={!chapters.length}
            onClick={() => {
              close();
              onExport();
            }}
          >
            <Share />
            Export
          </button>
          <Link to={{ page: "settings" }} onClick={close}>
            <Settings />
            Settings
          </Link>
        </div>
      )}
    </Popover>
  );
}

function ChapterList({
  slug,
  chapters,
  draft,
  number,
  onOpen,
}: {
  slug: string;
  chapters: ChapterSummary[];
  draft: ChapterSummary | null;
  number?: number;
  onOpen: () => void;
}) {
  const here = useRef<HTMLAnchorElement>(null);
  // Browsers may return a promise from scrolling, which an effect must not return.
  useEffect(() => void here.current?.scrollIntoView?.({ block: "center" }), []);
  const illustrated = chapters.some((item) => item.scene);
  return (
    <nav className="chapter-list" aria-label="Chapters">
      {chapters.map((item) => (
        <Link
          key={item.number}
          ref={item.number === number ? here : undefined}
          to={{ page: "read", slug, chapter: item.number }}
          aria-current={item.number === number ? "page" : undefined}
          onClick={onOpen}
        >
          {item === draft ? (
            <span className="thumbnail">
              <i className="spinner" />
            </span>
          ) : item.scene ? (
            <img
              className="thumbnail"
              loading="lazy"
              src={smallPicture(item.scene)}
              alt=""
            />
          ) : (
            illustrated && <span className="thumbnail">{item.number}</span>
          )}
          <span>{item.title}</span>
        </Link>
      ))}
    </nav>
  );
}
