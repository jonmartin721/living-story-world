import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "./api/client";
import type {
  ChapterOptions,
  ChapterSummary,
  DamagedWorld,
  FinishedChapter,
  Sample,
  SearchHit,
  SettingsResponse,
  SettingsUpdateRequest,
  WorldDetail,
  WorldSummary,
} from "./api/types";
import { Confirmation } from "./components/Dialog";
import { ToastShelf } from "./components/ToastShelf";
import { FirstRun } from "./features/library/FirstRun";
import { Library } from "./features/library/Library";
import { NarrationBar } from "./features/narration/NarrationBar";
import { useNarration } from "./features/narration/useNarration";
import { draftOf, Reader, type WorldActions } from "./features/reader/Reader";
import { placeSaved } from "./features/reader/readingPlace";
import { SearchDialog } from "./features/search/SearchDialog";
import { SettingsPage } from "./features/settings/SettingsPage";
import { useFirstServer } from "./features/settings/useFirstServer";
import { ExportDialog } from "./features/worlds/ExportDialog";
import { WorldEditor } from "./features/worlds/WorldEditor";
import { type Failure, useWriter } from "./features/writing/useWriter";
import { WritingBar } from "./features/writing/WritingBar";
import { go, goBack, routeAt, topOfPage, useRoute } from "./hooks/useRoute";
import { useMediaQuery } from "./hooks/useMediaQuery";
import { useToastQueue } from "./hooks/useToastQueue";
import { useWorld } from "./hooks/useWorld";
import { applyColors } from "./shared/colors";
import { latestOf } from "./shared/latest";
import { readSaved, save } from "./shared/storage";

const optionsKey = "storyworld.chapterOptions";
const usualOptions: ChapterOptions = {
  no_images: false,
  chapter_length: "medium",
};

/** Something other than a chapter that is being made for a world. */
type Task = { slug: string; label: string; person?: string };

/** Gives a page the focus when what had it is gone. */
function focusHeading() {
  if (document.activeElement !== document.body) return;
  const heading = document.querySelector("h1");
  if (!heading) return;
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
}

export function App() {
  const route = useRoute();
  const slug = "slug" in route ? route.slug : undefined;
  const number = route.page === "read" ? route.chapter : undefined;
  const { toasts, pushToast, dismissToast } = useToastQueue();
  const [worlds, setWorlds] = useState<WorldSummary[] | null>(null);
  const [damaged, setDamaged] = useState<DamagedWorld[]>([]);
  const [sample, setSample] = useState<Sample | null>(null);
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const lastChange = useRef(0);
  const [loadError, setLoadError] = useState("");
  const [options, setOptions] = useState(
    () =>
      readSaved<ChapterOptions>(
        optionsKey,
        (value) => !!value && typeof value === "object" && "no_images" in value,
      ) ?? usualOptions,
  );
  const [tasks, setTasks] = useState<Task[]>([]);
  const task = tasks.find((item) => item.slug === slug);
  // Whether a chapter from before this page was opened has been looked for.
  const [looked, setLooked] = useState(false);
  const [people, setPeople] = useState<{ wanted?: string } | null>(null);
  const small = useMediaQuery("(max-width: 1100px)");
  const covered = route.page === "read" && !!people && small;
  const [searching, setSearching] = useState(false);
  const [exporting, setExporting] = useState<WorldDetail | null>(null);
  const [deleting, setDeleting] = useState<WorldSummary | null>(null);
  // The chapter to show from its end.
  const [endOf, setEndOf] = useState<number>();
  const { world, text, error: worldError, reload, setWorld } = useWorld(
    slug,
    number,
  );
  const titleOf = (wanted: string) =>
    worlds?.find((item) => item.slug === wanted)?.title ??
    (world?.config.slug === wanted ? world.config.title : wanted);
  const fail = (error: unknown) =>
    pushToast((error as Error).message, { tone: "error" });

  const loadWorlds = async () => {
    await placeSaved();
    const all = await api.listWorlds();
    const found = all.filter((item): item is WorldSummary => "slug" in item);
    if (!found.length) setSample(await api.getSample().catch(() => null));
    setWorlds(found);
    setDamaged(all.filter((item): item is DamagedWorld => "problem" in item));
  };
  const load = () => {
    setLoadError("");
    Promise.all([loadWorlds(), api.getSettings().then(setSettings)]).catch(
      (error: Error) => setLoadError(error.message),
    );
  };
  useEffect(load, []);
  useEffect(() => {
    if (route.page === "library" && worlds) void loadWorlds().catch(fail);
  }, [route.page]);

  const writer = useWriter({
    settings,
    waiting: !looked || !!tasks.length,
    onSaved: async (saved, chapter) => {
      if (saved === slug) await reload(chapter);
      await loadWorlds().catch(fail);
    },
    onFinished: (finished: string, chapter: FinishedChapter | null) => {
      if (!chapter) {
        pushToast("Stopped. Nothing was saved.");
        return;
      }
      if (route.page === "read" && finished === slug && chapter.number === number)
        return;
      pushToast(`${chapter.title} is ready.`, {
        action: {
          label: "Read",
          run: () =>
            go({ page: "read", slug: finished, chapter: chapter.number }),
        },
      });
    },
    onFailed: async (failed) => {
      // The chapter may have been written somewhere else.
      if (failed === slug) await reload(number);
    },
  });
  const { current } = writer;
  const isOutdated = ({ slug, request }: Failure) =>
    !!request &&
    world?.config.slug === slug &&
    latestOf(world) !== request.latest;

  // A chapter may be on its way from before this page was opened.
  useEffect(() => {
    if (!worlds) return;
    const writing = worlds.filter((item) => item.writing);
    const found = writing.find((item) => item.slug === slug) ?? writing[0];
    if (!found || current) {
      setLooked(true);
      return;
    }
    void writer
      .attach(found.slug)
      .catch(fail)
      .finally(() => setLooked(true));
  }, [worlds]);

  // Follow a new chapter from the end of the one before it, or from the start of the world.
  const begun =
    current?.request && !current.saved
      ? `${current.slug}/${current.number}`
      : "";
  useEffect(() => {
    if (!begun || route.page !== "read" || slug !== current!.slug) return;
    const next = current!.number!;
    if (number === undefined || number === next - 1 || number === next) {
      go({ page: "read", slug, chapter: next });
      window.scrollTo({ top: 0, behavior: "instant" });
    }
  }, [begun]);

  // Without a chapter that is there, go on where reading stopped or to the latest one.
  const draft = world && draftOf(world, writer);
  const live = !!draft && draft.number === number;
  const unknown =
    route.page === "read" &&
    !!world &&
    !live &&
    !world.chapters.some((item) => item.number === number);
  const missing = unknown && looked;
  useEffect(() => {
    if (!missing || !slug) return;
    const last = world.chapters[world.chapters.length - 1];
    const chapter =
      number === undefined
        ? (world.reading?.chapter ?? draft?.number)
        : last?.number;
    if (number !== undefined) setEndOf(chapter);
    if (chapter !== number)
      go({ page: "read", slug, chapter }, { replace: true });
  }, [missing, draft?.number]);
  useEffect(() => {
    if (endOf !== undefined && number !== endOf && !missing)
      setEndOf(undefined);
  }, [number]);

  // Leaves room at the end of the page for what the dock covers.
  const dock = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const observer = new ResizeObserver(([{ contentRect }]) =>
      document.documentElement.style.setProperty(
        "--dock",
        `${contentRect.height}px`,
      ),
    );
    observer.observe(dock.current!);
    return () => observer.disconnect();
  }, []);

  // The reader looks after its own place.
  useLayoutEffect(() => {
    if (route.page !== "read")
      window.scrollTo({ top: topOfPage(), behavior: "instant" });
  }, [route.page]);
  useEffect(focusHeading, [route.page, slug, number, !!world]);
  useEffect(() => {
    if (live) focusHeading();
  }, [live]);

  const chapter = world?.chapters.find((item) => item.number === number);
  const narration = useNarration(
    route.page !== "read" || !world || unknown
      ? null
      : live
        ? "draft"
        : `${slug}/${chapter?.filename}`,
  );
  const { narrator } = narration;
  const [listening, setListening] = useState<boolean>();
  useEffect(() => {
    if (!narrator) {
      setListening(undefined);
      return;
    }
    const update = () => setListening(narrator.getState().playing);
    update();
    return narrator.subscribe(update);
  }, [narrator]);

  const palette =
    world?.colors ??
    worlds?.find((item) => item.slug === slug)?.colors ??
    worlds?.[0]?.colors ??
    sample?.colors;
  const colors = settings?.reader_colors ?? "pictures";
  useEffect(() => {
    if (palette && settings) applyColors(palette, colors);
  }, [palette, colors, !settings]);

  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k")
        return;
      event.preventDefault();
      if (!document.querySelector("dialog[open]")) setSearching(true);
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  }, []);

  /** Shows a change at once, and takes it back if it can't be saved. */
  const changeSettings = async (change: SettingsUpdateRequest) => {
    const turn = ++lastChange.current;
    setSettings((before) => before && { ...before, ...change });
    try {
      await api.updateSettings(change);
      if ("speech_voice" in change || "speech_base_url" in change)
        narrator?.changeVoice();
    } finally {
      const saved = await api.getSettings();
      // A later change is already on the page.
      if (turn === lastChange.current) setSettings(saved);
    }
  };

  const firstServer = useFirstServer({
    settings,
    shown: route.page === "library" && !worlds?.length,
    onChange: (change) => void changeSettings(change).catch(fail),
    onFound: ({ name }) =>
      pushToast(`${name} is running. It writes the next chapters.`, {
        action: {
          label: "Settings",
          run: () => go({ page: "settings" }),
        },
      }),
  });

  /** Resolves to whether it worked. */
  const perform = async (work: Task, run: () => Promise<unknown>) => {
    setTasks((all) => [...all, work]);
    try {
      await run();
      return true;
    } catch (error) {
      fail(error);
      return false;
    } finally {
      setTasks((all) => all.filter((item) => item !== work));
    }
  };
  const changePerson = (
    label: string,
    person: string,
    run: () => ReturnType<typeof api.drawPortrait>,
  ) =>
    perform({ slug: slug!, label, person }, async () => {
      const changed = await run();
      setWorld((open) =>
        open && open.config.slug === slug
          ? {
              ...open,
              state: {
                ...open.state,
                characters: { ...open.state.characters, [changed.id]: changed },
              },
            }
          : open,
      );
    });
  const change = (
    label: string,
    run: () => Promise<unknown>,
    chapterNumber?: number,
  ) =>
    perform({ slug: slug!, label }, async () => {
      try {
        await run();
      } finally {
        // When it failed, something else may have changed the world.
        await reload(chapterNumber);
      }
    });
  const changeChapter = (
    label: string,
    chapterNumber: number,
    run: () => Promise<unknown>,
  ) => void change(label, run, chapterNumber);
  const changeNotes = (run: () => Promise<unknown>) => change("", run);
  const actions: WorldActions = {
    chooseVersion: (n, version) =>
      changeChapter("", n, () => api.chooseVersion(world!, n, version)),
    newPicture: (n) =>
      changeChapter("Drawing the picture", n, () =>
        api.regenerateImage(slug!, n),
      ),
    previousPicture: (n) =>
      changeChapter("", n, () => api.usePreviousImage(slug!, n)),
    deleteChapter: (n) =>
      changeChapter("", n, () => api.deleteChapter(world!, n)),
    drawPortrait: (id, looks) =>
      changePerson(
        `Drawing ${world?.state.characters[id]?.name ?? "the portrait"}`,
        id,
        () => api.drawPortrait(slug!, id, looks),
      ),
    previousPortrait: (id) =>
      void changePerson("", id, () => api.usePreviousPortrait(slug!, id)),
    correct: (kind, id, changes) =>
      changeNotes(() => api.correctEntry(world!, kind, id, changes)),
    join: (kind, id, into, changes) =>
      changeNotes(() => api.joinEntries(world!, kind, id, into, changes)),
    forget: (kind, id) => changeNotes(() => api.forgetEntry(world!, kind, id)),
    correctSummary: (n, summary) =>
      changeNotes(() => api.correctSummary(world!, n, summary)),
  };

  const openHit = (hit: SearchHit, wanted: string) => {
    setSearching(false);
    const { kind, id } = hit;
    let chapter = hit.chapter ?? undefined;
    if (kind === "person" || kind === "place") {
      const list = kind === "person" ? "characters" : "locations";
      setPeople({ wanted: `${list}/${id}` });
      // The page stays where it is, unless they only appear later.
      const here = hit.slug === slug ? number : undefined;
      const reading =
        here ?? worlds?.find((item) => item.slug === hit.slug)?.resume?.chapter;
      if (!chapter || (reading && reading >= chapter)) chapter = here;
    }
    go({
      page: "read",
      slug: hit.slug,
      chapter,
      find: kind === "text" ? wanted : undefined,
    });
  };
  const openExport = async (wanted: string) => {
    try {
      setExporting(
        world?.config.slug === wanted ? world : await api.getWorld(wanted),
      );
    } catch (error) {
      fail(error);
    }
  };
  const listen = (wanted: ChapterSummary) => {
    if (!narrator) narration.start(slug!, wanted.filename);
    else if (listening) narrator.pause();
    else narrator.play();
  };

  const loading = (
    <main className="problem problem--page loading">
      <i className="spinner" />
      <p>Loading</p>
    </main>
  );
  const page = () => {
    if (loadError || (worldError && !world))
      return (
        <main className="problem problem--page" role="alert">
          <p>{loadError || worldError}</p>
          <button
            type="button"
            className="button"
            onClick={() => (loadError ? load() : void reload())}
          >
            Try again
          </button>
          {!loadError && (
            <button
              type="button"
              className="button button--quiet"
              onClick={() => go({ page: "library" })}
            >
              Library
            </button>
          )}
        </main>
      );
    if (!settings || !worlds) return loading;
    if (route.page === "settings")
      return (
        <SettingsPage
          settings={settings}
          section={route.section}
          onChange={changeSettings}
          onClearKeys={async () => {
            await api.clearKeys();
            setSettings(await api.getSettings());
          }}
          onClose={goBack}
        />
      );
    if (route.page === "new")
      return (
        <WorldEditor
          settings={settings}
          onSubmit={async (input, write) => {
            const created = await api.createWorld(input);
            await loadWorlds();
            go({ page: "read", slug: created.slug }, { replace: true });
            if (write)
              writer.start({
                kind: "next",
                slug: created.slug,
                options,
                number: 1,
                latest: "",
              });
          }}
          onClose={goBack}
        />
      );
    if (route.page === "library")
      return worlds.length ? (
        <Library
          worlds={worlds}
          damaged={damaged}
          writing={current?.slug}
          colors={colors}
          onSearch={() => setSearching(true)}
          onExport={(item) => void openExport(item.slug)}
          onDelete={setDeleting}
        />
      ) : (
        <FirstRun
          settings={settings}
          sample={sample}
          damaged={damaged}
          servers={firstServer.servers}
          looking={firstServer.looking}
          onRead={async () => {
            try {
              const opened = await api.openSample();
              // Another page may have been opened while it was copied.
              if (routeAt(window.location.hash).page === "library")
                go({ page: "read", slug: opened.slug, chapter: 1 });
              await loadWorlds();
            } catch (error) {
              fail(error);
            }
          }}
          onUse={firstServer.use}
          onLook={firstServer.look}
        />
      );
    if (!world) return loading;
    if (route.page === "edit")
      return (
        <WorldEditor
          key={slug}
          world={world}
          settings={settings}
          onSubmit={async (input) => {
            await api.updateWorld(slug!, input);
            await Promise.all([loadWorlds(), reload()]);
            goBack();
          }}
          onClose={goBack}
        />
      );
    // It is about to open another chapter.
    if (unknown && (number !== undefined || world.reading || draft || !looked))
      return null;
    return (
      <Reader
        key={slug}
        world={world}
        number={number}
        text={text}
        textError={worldError}
        atEnd={endOf === number && number !== undefined}
        find={route.find}
        settings={settings}
        writer={writer}
        options={options}
        busy={!!task}
        drawing={task?.label ? task.person : undefined}
        people={people}
        covered={covered}
        listening={listening}
        actions={actions}
        onReload={() => void reload(number)}
        onOptions={(next) => {
          setOptions(next);
          save(optionsKey, next);
        }}
        onDisplay={(change) => void changeSettings(change).catch(fail)}
        onPeople={setPeople}
        onListen={listen}
        onSearch={() => setSearching(true)}
        onExport={() => void openExport(slug!)}
      />
    );
  };

  return (
    <>
      {page()}
      <p className="visually-hidden" role="status">
        {current && !writer.saved && "Writing the chapter"}
        {writer.saved && "The chapter is ready"}
      </p>
      <div ref={dock} className="dock" inert={covered}>
        <WritingBar
          writer={writer}
          titleOf={titleOf}
          shown={route.page === "read" ? { slug: slug!, number } : undefined}
          isOutdated={isOutdated}
          drawing={task?.label ? task : tasks.find(({ label }) => label)}
          onError={(message) => pushToast(message, { tone: "error" })}
        />
        {narrator && settings && chapter && route.page === "read" && (
          <NarrationBar
            narrator={narrator}
            title={chapter.title}
            settings={settings}
            onVoice={(voice) =>
              void changeSettings({ speech_voice: voice }).catch(fail)
            }
            onSettings={() => go({ page: "settings", section: "narration" })}
            onClose={() => {
              narration.stop();
              document
                .querySelector<HTMLElement>(".listen")
                ?.focus({ preventScroll: true });
            }}
          />
        )}
      </div>
      {searching && (
        <SearchDialog
          worlds={worlds ?? []}
          onOpen={openHit}
          onClose={() => setSearching(false)}
        />
      )}
      {exporting && (
        <ExportDialog world={exporting} onClose={() => setExporting(null)} />
      )}
      {deleting && (
        <Confirmation
          title={`Delete ${deleting.title}?`}
          action="Delete world"
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            try {
              await api.deleteWorld(deleting.slug);
              writer.forget(deleting.slug);
              await loadWorlds();
            } catch (error) {
              fail(error);
            }
          }}
        >
          All its chapters and pictures are deleted too.
        </Confirmation>
      )}
      <ToastShelf toasts={toasts} onDismiss={dismissToast} />
    </>
  );
}
