import {
  BookOpen,
  Ellipsis,
  Pencil,
  Plus,
  Search,
  Settings,
  Share,
  Trash2,
} from "lucide-react";
import type { DamagedWorld, WorldSummary } from "../../api/types";
import { Link } from "../../components/Link";
import { Popover } from "../../components/Popover";
import { colorsOf } from "../../shared/colors";
import { smallPicture } from "../../shared/pictures";
import { DamagedWorlds } from "./DamagedWorlds";
import { dayOf } from "./when";

type Actions = {
  onExport: (world: WorldSummary) => void;
  onDelete: (world: WorldSummary) => void;
};

function statusOf(world: WorldSummary, writing: boolean) {
  if (writing) return "Being written";
  if (!world.chapter_count) return "No chapters yet";
  if (world.new_chapter) return "New chapter";
  if (world.last_read) return dayOf(world.last_read);
  return world.chapter_count === 1
    ? "1 chapter"
    : `${world.chapter_count} chapters`;
}

/** What continuing the world leads to. */
function resumeOf(world: WorldSummary) {
  if (!world.resume) return world.theme;
  const { title, minutes } = world.resume;
  return minutes
    ? `${title}, ${minutes} min left`
    : `${title}, choose what happens next`;
}

export function Library({
  worlds,
  damaged,
  writing,
  colors,
  onSearch,
  ...actions
}: {
  /** The one read last comes first. */
  worlds: WorldSummary[];
  damaged: DamagedWorld[];
  /** The world that is being written in. */
  writing?: string;
  colors: string;
  onSearch: () => void;
} & Actions) {
  const [first, ...others] = worlds;
  return (
    <>
      <main className="library">
        <section className={first.cover ? "hero" : "hero hero--bare"}>
          {first.cover && (
            <div className="picture">
              <img src={first.cover} alt="" />
            </div>
          )}
          <header className="bar">
            <strong className="pill brand">Living Storyworld</strong>
            <span className="grow" />
            <button
              type="button"
              className="pill"
              aria-label="Search"
              onClick={onSearch}
            >
              <Search />
              <span>Search</span>
            </button>
            <Link className="pill" to={{ page: "new" }} aria-label="New world">
              <Plus />
              <span>New world</span>
            </Link>
            <Link
              className="icon-button pill"
              to={{ page: "settings" }}
              aria-label="Settings"
              title="Settings"
            >
              <Settings />
            </Link>
          </header>
          <div className="hero__text">
            <h1 className={first.title.length > 50 ? "small" : undefined}>
              {first.title}
            </h1>
            <div className="hero__row">
              <Link className="cta" to={{ page: "read", slug: first.slug }}>
                <BookOpen />
                {first.chapter_count ? "Continue" : "Begin"}
              </Link>
              <span>
                {writing === first.slug ? "Being written" : resumeOf(first)}
              </span>
              <WorldMenu
                className="popover--end"
                world={first}
                writing={writing === first.slug}
                {...actions}
              />
            </div>
          </div>
        </section>
        {!!others.length && (
          <section className="tiles" aria-label="Other worlds">
            {others.map((world) => (
              <article
                key={world.slug}
                className="tile"
                style={colorsOf(world.colors, colors)}
              >
                {world.cover && (
                  <img
                    className="tile__picture"
                    loading="lazy"
                    src={smallPicture(world.cover)}
                    alt=""
                  />
                )}
                <h2>
                  <Link to={{ page: "read", slug: world.slug }}>
                    {world.title}
                  </Link>
                </h2>
                {!world.cover && <p>{world.theme}</p>}
                <div className="tile__row">
                  <span
                    className={
                      world.new_chapter && writing !== world.slug
                        ? "tile__new"
                        : undefined
                    }
                  >
                    {statusOf(world, writing === world.slug)}
                  </span>
                  <WorldMenu
                    className="popover--end popover--up"
                    world={world}
                    writing={writing === world.slug}
                    {...actions}
                  />
                </div>
              </article>
            ))}
          </section>
        )}
        <DamagedWorlds worlds={damaged} />
      </main>
    </>
  );
}

function WorldMenu({
  className,
  world,
  writing,
  onExport,
  onDelete,
}: { className: string; world: WorldSummary; writing: boolean } & Actions) {
  return (
    <Popover
      label={`More for ${world.title}`}
      button={<Ellipsis />}
      className={className}
    >
      {(close) => (
        <div className="menu">
          <Link to={{ page: "edit", slug: world.slug }}>
            <Pencil />
            Edit world
          </Link>
          <button
            type="button"
            disabled={!world.chapter_count}
            onClick={() => {
              close();
              onExport(world);
            }}
          >
            <Share />
            Export
          </button>
          <button
            type="button"
            disabled={writing}
            onClick={() => {
              close();
              onDelete(world);
            }}
          >
            <Trash2 />
            Delete world
          </button>
        </div>
      )}
    </Popover>
  );
}
