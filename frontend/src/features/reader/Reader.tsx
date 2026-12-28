import {
  ArrowLeft,
  ArrowRight,
  Check,
  LayoutGrid,
  Pause,
  Play,
  Search,
  Users,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type {
  ChapterOptions,
  ChapterSummary,
  Correction,
  EntryKind,
  SettingsResponse,
  SettingsUpdateRequest,
  WorldDetail,
} from "../../api/types";
import { Confirmation } from "../../components/Dialog";
import { IconButton } from "../../components/IconButton";
import { Link } from "../../components/Link";
import { go, leave } from "../../hooks/useRoute";
import { isForPage } from "../../shared/keys";
import { latestOf } from "../../shared/latest";
import { PeoplePanel } from "../people/PeoplePanel";
import { hasProviderKey } from "../settings/connections";
import { ChapterOptionsRow } from "../writing/ChapterOptionsRow";
import type { Writer } from "../writing/useWriter";
import { WhatNext } from "../writing/WhatNext";
import { ChapterMenu } from "./ChapterMenu";
import { ChapterPage } from "./ChapterPage";
import { ChapterTools } from "./ChapterTools";
import { DisplayMenu } from "./DisplayMenu";
import { PictureViewer, type Picture } from "./PictureViewer";
import { draftChapter } from "./storyText";
import { useScrolled } from "./useScrolled";

export type WorldActions = {
  chooseVersion: (number: number, version: number) => void;
  newPicture: (number: number) => void;
  previousPicture: (number: number) => void;
  drawPortrait: (id: string, looks: string) => Promise<boolean>;
  previousPortrait: (id: string) => void;
  correct: (
    kind: EntryKind,
    id: string,
    changes: Correction,
  ) => Promise<boolean>;
  join: (
    kind: EntryKind,
    id: string,
    into: string,
    changes: Correction,
  ) => Promise<boolean>;
  forget: (kind: EntryKind, id: string) => Promise<boolean>;
  correctSummary: (number: number, summary: string) => Promise<boolean>;
  deleteChapter: (number: number) => void;
};

/** Takes one more than is there while the latest chapter is being written. */
export function draftOf(world: WorldDetail, writer: Writer) {
  const { current } = writer;
  return current && !current.saved && current.slug === world.config.slug
    ? draftChapter(current.number ?? world.state.next_chapter, writer.draft)
    : null;
}

export function Reader({
  world,
  number,
  text,
  textError,
  atEnd,
  find,
  settings,
  writer,
  options,
  busy,
  drawing,
  people,
  covered,
  listening,
  actions,
  onReload,
  onOptions,
  onDisplay,
  onPeople,
  onListen,
  onSearch,
  onExport,
}: {
  world: WorldDetail;
  /** The chapter to show. Undefined in a world without chapters. */
  number?: number;
  text?: string;
  textError: string;
  /** Show the end of the chapter instead of where reading stopped. */
  atEnd: boolean;
  find?: string;
  settings: SettingsResponse;
  writer: Writer;
  options: ChapterOptions;
  /** A picture or a chapter of this world is being changed. */
  busy: boolean;
  /** Whose portrait is being drawn. */
  drawing?: string;
  people: { wanted?: string } | null;
  /** Whether the people are on top of the page. */
  covered: boolean;
  /** Whether the chapter is being read aloud. Undefined while the player is closed. */
  listening?: boolean;
  actions: WorldActions;
  onReload: () => void;
  onOptions: (options: ChapterOptions) => void;
  onDisplay: (change: SettingsUpdateRequest) => void;
  onPeople: (people: { wanted?: string } | null) => void;
  onListen: (chapter: ChapterSummary) => void;
  onSearch: () => void;
  onExport: () => void;
}) {
  const { slug, title } = world.config;
  const { chapters } = world;
  const scrolled = useScrolled();
  const [picture, setPicture] = useState<Picture | null>(null);
  const [deleting, setDeleting] = useState(false);
  const opened = useRef(number);
  const moved = useRef(false);
  const peopleButton = useRef<HTMLButtonElement>(null);
  if (number !== opened.current) moved.current = true;

  const draft = draftOf(world, writer);
  const live = !!draft && draft.number === number;
  const index = chapters.findIndex((item) => item.number === number);
  const chapter = live ? draft : (chapters[index] ?? null);
  const latest = chapters[chapters.length - 1];
  // While the next chapter is being written, this one has its answer.
  const answered = !!draft && !!latest && draft.number > latest.number;
  const isLatest = !live && !!chapter && chapter === latest && !answered;
  const request =
    answered && chapter === latest ? writer.current?.request : undefined;
  const answer =
    request?.kind === "next"
      ? request
      : {
          choice_id: chapter?.selected_choice_id,
          own_choice: chapter?.own_choice,
        };
  const before = live
    ? chapters.filter((item) => item.number < draft.number).pop()
    : chapters[index - 1];
  const after = live
    ? undefined
    : (chapters[index + 1] ??
      (draft && draft.number > (number ?? 0) ? draft : undefined));
  const waiting = writer.queued.find((item) => item.slug === slug);
  const queued = waiting && (waiting.kind === "next" ? waiting : {});
  const working = busy || !!waiting || writer.current?.slug === slug;
  const canDraw = settings.image_provider !== "none";

  const closePeople = () =>
    leave(() => {
      onPeople(null);
      peopleButton.current!.focus();
    });
  const open = (item?: ChapterSummary) =>
    item && go({ page: "read", slug, chapter: item.number });
  const write = (
    request:
      | { kind: "next"; choice_id?: string; own_choice?: string }
      | { kind: "rewrite"; change?: string },
  ) =>
    writer.start(
      request.kind === "rewrite"
        ? {
            ...request,
            slug,
            options,
            latest: latestOf(world),
            number: number!,
          }
        : {
            ...request,
            slug,
            options,
            latest: latestOf(world),
            number: world.state.next_chapter,
          },
    );

  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (!isForPage(event)) return;
      // With Shift they select text.
      const turns = !covered && !event.shiftKey;
      if (event.key === "ArrowLeft" && turns) open(before);
      if (event.key === "ArrowRight" && turns) open(after);
      if (event.key === "Escape" && people) {
        // The same key would close the question that may come next.
        event.preventDefault();
        closePeople();
      }
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  useEffect(() => {
    document.title = chapter ? `${chapter.title}, ${title}` : title;
    return () => {
      document.title = "Living Storyworld";
    };
  }, [chapter?.title, title]);

  const reading = world.reading;
  const start = atEnd
    ? 1
    : !moved.current && reading && reading.chapter === number
      ? reading.place
      : 0;
  const needsKey = canDraw &&
    !options.no_images &&
    settings.image_provider !== "comfyui" &&
    !hasProviderKey(settings, settings.image_provider) && (
      <p className="note">
        Pictures need an API key.{" "}
        <Link
          className="link"
          to={{ page: "settings", section: "pictures" }}
        >
          Add one in Settings
        </Link>
      </p>
    );

  let page: ReactNode;
  if (!chapter)
    page = (
      <article className="chapter chapter--bare beginning">
        <h1>{title}</h1>
        <p>{world.config.theme}</p>
        <div className="beginning__row">
          <button
            type="button"
            className="cta"
            disabled={!!queued}
            onClick={() => write({ kind: "next" })}
          >
            Write the first chapter
          </button>
          <ChapterOptionsRow
            options={options}
            canDraw={canDraw}
            onChange={onOptions}
          />
        </div>
        {needsKey}
      </article>
    );
  else
    page = (
      <ChapterPage
        key={chapter.number}
        slug={slug}
        chapter={chapter}
        text={live ? writer.draft : text}
        live={live}
        start={start}
        find={find}
        settings={settings}
        onPicture={setPicture}
      >
        {isLatest ? (
          <>
            <WhatNext
              slug={slug}
              chapter={chapter}
              queued={queued}
              options={options}
              canDraw={canDraw}
              onOptions={onOptions}
              onNext={(next) => write({ kind: "next", ...next })}
            />
            {needsKey}
          </>
        ) : (
          <Picked
            choices={chapter.choices}
            id={answer.choice_id}
            own={answer.own_choice}
          />
        )}
        {!live && (
          <ChapterTools
            chapter={chapter}
            latest={isLatest}
            busy={working}
            options={options}
            canDraw={canDraw}
            onOptions={onOptions}
            onRewrite={(change) =>
              write({ kind: "rewrite", change: change || undefined })
            }
            onVersion={(version) =>
              actions.chooseVersion(chapter.number, version)
            }
            onNewPicture={() => actions.newPicture(chapter.number)}
            onPreviousPicture={() => actions.previousPicture(chapter.number)}
            onDelete={() => setDeleting(true)}
          />
        )}
        {(before || after) && !live && (
          <nav className="pager" aria-label="Previous and next chapter">
            {before && (
              <Link to={{ page: "read", slug, chapter: before.number }}>
                <ArrowLeft />
                <span>{before.title}</span>
              </Link>
            )}
            {after && (
              <Link
                className="pager__next"
                to={{ page: "read", slug, chapter: after.number }}
              >
                <span>{after.title}</span>
                <ArrowRight />
              </Link>
            )}
          </nav>
        )}
      </ChapterPage>
    );

  return (
    <div className={people ? "reader reader--people" : "reader"}>
      <header className={scrolled ? "bar bar--solid" : "bar"}>
        <Link
          className="icon-button pill bar__library"
          to={{ page: "library" }}
          aria-label="Library"
          title="Library"
        >
          <LayoutGrid />
        </Link>
        <ChapterMenu
          slug={slug}
          title={title}
          chapters={chapters}
          draft={draft}
          number={number}
          onSearch={onSearch}
          onExport={onExport}
        />
        <span className="grow" />
        {chapter && !live && text !== undefined && (
          <button
            type="button"
            className={`pill listen ${listening === undefined ? "" : "pill--on"}`}
            aria-label={listening ? "Pause" : "Listen"}
            onClick={() => onListen(chapter)}
          >
            {listening ? <Pause /> : <Play />}
            <span>{listening ? "Pause" : "Listen"}</span>
          </button>
        )}
        <IconButton
          ref={peopleButton}
          icon={Users}
          label="People"
          className={people ? "pill pill--on" : "pill"}
          aria-pressed={!!people}
          onClick={() => (people ? closePeople() : onPeople({}))}
        />
        <DisplayMenu settings={settings} onChange={onDisplay} />
        <IconButton
          icon={Search}
          label="Search (Ctrl+K)"
          className="pill bar__search"
          onClick={onSearch}
        />
      </header>
      <main inert={covered}>{page}</main>
      {textError && (
        <div className="problem" role="alert">
          <p>{textError}</p>
          <button type="button" className="button" onClick={onReload}>
            Try again
          </button>
        </div>
      )}
      {people && (
        <PeoplePanel
          world={world}
          chapter={live ? null : chapter}
          latest={live || isLatest}
          wanted={people.wanted}
          busy={working}
          drawing={drawing}
          canDraw={canDraw}
          onDraw={actions.drawPortrait}
          onPrevious={actions.previousPortrait}
          onPicture={setPicture}
          onCorrect={actions.correct}
          onJoin={actions.join}
          onForget={actions.forget}
          onSummary={actions.correctSummary}
          onClose={closePeople}
        />
      )}
      {picture && (
        <PictureViewer picture={picture} onClose={() => setPicture(null)} />
      )}
      {deleting && chapter && (
        <Confirmation
          title={`Delete ${chapter.title}?`}
          action="Delete chapter"
          onClose={() => setDeleting(false)}
          onConfirm={() => actions.deleteChapter(chapter.number)}
        >
          Its picture and all its versions are deleted too.
        </Confirmation>
      )}
    </div>
  );
}

/** What the reader chose at the end of an earlier chapter. */
function Picked({
  choices,
  id,
  own,
}: {
  choices: ChapterSummary["choices"];
  id?: string | null;
  own?: string | null;
}) {
  const choice = own ?? choices.find((item) => item.id === id)?.text;
  return choice ? (
    <p className="picked">
      <Check />
      <span>{choice}</span>
    </p>
  ) : null;
}
