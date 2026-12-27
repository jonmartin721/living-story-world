import { CircleAlert, Clock, X } from "lucide-react";
import { useEffect, useState } from "react";
import { IconButton } from "../../components/IconButton";
import { Link } from "../../components/Link";
import { go } from "../../hooks/useRoute";
import type { Writer } from "./useWriter";

/** What is being written, on every page. */
export function WritingBar({
  writer,
  titleOf,
  shown,
  outdated,
  drawing,
  onError,
}: {
  writer: Writer;
  titleOf: (slug: string) => string;
  /** The chapter on the page. */
  shown?: { slug: string; number?: number };
  /** What failed is written by now, so there is nothing to try again. */
  outdated: boolean;
  /** A picture that is drawn on its own, without a chapter. */
  drawing?: { slug: string; label: string };
  onError: (message: string) => void;
}) {
  const { current, stage, failure, queued, stopping } = writer;
  const [asking, setAsking] = useState(false);
  const picture = stage === "image";
  const unfinished = stage === "text";
  const words = !!writer.draft && !picture;
  useEffect(() => setAsking(false), [current?.slug, current?.number, picture]);

  const stop = (keep: boolean) => {
    setAsking(false);
    writer.stop(keep).catch((error: Error) => onError(error.message));
  };

  const failed = failure && (
    <div className="failure" role="alert">
      <CircleAlert />
      <p>
        {failure.slug !== shown?.slug && <b>{titleOf(failure.slug)}: </b>}
        {failure.message}
      </p>
      {!outdated && failure.request && (
        <button
          type="button"
          className="button"
          onClick={() => writer.start(failure.request!)}
        >
          Try again
        </button>
      )}
      {!outdated && (
        <Link className="button button--quiet" to={{ page: "settings" }}>
          Settings
        </Link>
      )}
      <IconButton icon={X} label="Dismiss" onClick={writer.dismiss} />
    </div>
  );
  // The page itself shows which world it is.
  const line = (slug: string, status: string) => (
    <p>
      {slug !== shown?.slug && <b>{titleOf(slug)}</b>}
      <span>{status}</span>
    </p>
  );
  const waiting = queued.map((request) => (
    <div key={request.slug} className="writing__line writing__line--waiting">
      <Clock />
      {line(
        request.slug,
        `${request.kind === "next" ? "Next chapter" : "The rewrite"} is waiting`,
      )}
      <button
        type="button"
        className="button button--quiet"
        onClick={() => writer.cancel(request)}
      >
        Don't write it
      </button>
    </div>
  ));
  const here =
    shown?.slug === current?.slug && shown?.number === current?.number;
  const status = stopping ? "Stopping" : writer.message.replace("...", ",");
  const working = current ? (
    <div
      className="writing__line"
      onKeyDown={(event) => event.key === "Escape" && setAsking(false)}
    >
      <i className="spinner" />
      {here ? (
        <p>{status}</p>
      ) : (
        <button
          type="button"
          className="writing__open"
          onClick={() =>
            go({ page: "read", slug: current.slug, chapter: current.number })
          }
        >
          <b>{titleOf(current.slug)}</b>
          <span>{status}</span>
        </button>
      )}
      {asking ? (
        <span className="writing__ask">
          {words && (
            <button
              type="button"
              className="button"
              autoFocus
              // A finished text is kept anyway.
              onClick={() => (unfinished ? stop(true) : setAsking(false))}
            >
              {unfinished ? "Keep this much" : "Keep it"}
            </button>
          )}
          <button
            type="button"
            className="button button--quiet"
            onClick={() => stop(false)}
          >
            Discard
          </button>
          <IconButton
            icon={X}
            label="Go on writing"
            autoFocus={!words}
            onClick={() => setAsking(false)}
          />
        </span>
      ) : (
        stage && (
          <button
            type="button"
            className="button button--quiet"
            disabled={stopping}
            onClick={() =>
              picture || !writer.draft ? stop(false) : setAsking(true)
            }
          >
            {picture ? "Skip picture" : "Stop"}
          </button>
        )
      )}
    </div>
  ) : (
    drawing && (
      <div className="writing__line" role="status">
        <i className="spinner" />
        {line(drawing.slug, drawing.label)}
      </div>
    )
  );
  return (
    <>
      {failed}
      {(working || waiting.length > 0) && (
        <div className="writing" role="group" aria-label="Writing">
          {working}
          {waiting}
        </div>
      )}
    </>
  );
}
