import { CircleAlert, X } from "lucide-react";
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
  drawing,
  onError,
}: {
  writer: Writer;
  titleOf: (slug: string) => string;
  /** The chapter on the page. */
  shown?: { slug: string; number?: number };
  /** A picture that is drawn on its own, without a chapter. */
  drawing?: string;
  onError: (message: string) => void;
}) {
  const { current, stage, failure, queued, stopping } = writer;
  const [asking, setAsking] = useState(false);
  const picture = stage === "image";
  const words = stage === "text" && !!writer.draft;
  useEffect(() => setAsking(false), [current?.slug, current?.number, picture]);

  const stop = (keep: boolean) => {
    setAsking(false);
    writer.stop(keep).catch((error: Error) => onError(error.message));
  };

  if (failure && !current) {
    const { slug, message, request } = failure;
    return (
      <div className="writing writing--failed" role="alert">
        <CircleAlert />
        <p>
          {slug !== shown?.slug && <b>{titleOf(slug)}: </b>}
          {message}
        </p>
        {request && (
          <button
            type="button"
            className="button"
            onClick={() => writer.start(request)}
          >
            Try again
          </button>
        )}
        <Link className="button button--quiet" to={{ page: "settings" }}>
          Settings
        </Link>
        <IconButton icon={X} label="Dismiss" onClick={writer.dismiss} />
      </div>
    );
  }
  if (!current)
    return drawing ? (
      <div className="writing" role="status">
        <i className="spinner" />
        <p>{drawing}</p>
      </div>
    ) : null;

  const here =
    shown?.slug === current.slug && shown.number === current.number;
  const status = stopping ? "Stopping" : writer.message.replace("...", ",");
  return (
    <div
      className="writing"
      role="group"
      aria-label="Writing"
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
      {queued ? (
        <>
          <p className="writing__next">Next chapter is waiting</p>
          <button
            type="button"
            className="button button--quiet"
            onClick={writer.cancelQueued}
          >
            Don't write it
          </button>
        </>
      ) : null}
      {asking ? (
        <span className="writing__ask">
          {words && (
            <button
              type="button"
              className="button"
              autoFocus
              onClick={() => stop(true)}
            >
              Keep this much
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
  );
}
