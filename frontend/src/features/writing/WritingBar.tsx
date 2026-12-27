import { CircleAlert, Clock, X } from "lucide-react";
import { useEffect, useState } from "react";
import { IconButton } from "../../components/IconButton";
import { Link } from "../../components/Link";
import { go } from "../../hooks/useRoute";
import type { Failure, Writer } from "./useWriter";

/** What is being written, on every page. */
export function WritingBar({
  writer,
  titleOf,
  shown,
  isOutdated,
  drawing,
  onError,
}: {
  writer: Writer;
  titleOf: (slug: string) => string;
  /** The chapter on the page. */
  shown?: { slug: string; number?: number };
  /** What failed is written by now, so there is nothing to try again. */
  isOutdated: (failure: Failure) => boolean;
  /** A picture that is drawn on its own, without a chapter. */
  drawing?: { slug: string; label: string };
  onError: (message: string) => void;
}) {
  const { current, stage, failures, queued, stopping } = writer;
  const [asking, setAsking] = useState(false);
  const [copied, setCopied] = useState<Failure | null>(null);
  const picture = stage === "image";
  const saving = stage === "saving";
  const unfinished = stage === "text";
  const words = !!writer.draft && !picture;
  useEffect(
    () => setAsking(false),
    [current?.slug, current?.number, picture, saving],
  );

  const stop = (keep: boolean) => {
    setAsking(false);
    writer.stop(keep).catch((error: Error) => onError(error.message));
  };

  const copy = (failure: Failure) =>
    navigator.clipboard.writeText(failure.unsaved!).then(
      () => setCopied(failure),
      () => onError("The chapter could not be copied."),
    );
  const failed = failures.map((failure, index) => (
    <div key={index} className="failure" role="alert">
      <CircleAlert />
      <p>
        {failure.slug !== shown?.slug && <b>{titleOf(failure.slug)}: </b>}
        {failure.message}
      </p>
      {failure.unsaved && (
        <button type="button" className="button" onClick={() => copy(failure)}>
          {copied === failure ? "Copied" : "Copy the chapter"}
        </button>
      )}
      {!isOutdated(failure) && failure.request && (
        <button
          type="button"
          className={failure.unsaved ? "button button--quiet" : "button"}
          onClick={() => writer.start(failure.request!)}
        >
          {failure.action ?? "Try again"}
        </button>
      )}
      {!isOutdated(failure) && (
        <Link className="button button--quiet" to={{ page: "settings" }}>
          Settings
        </Link>
      )}
      <IconButton
        icon={X}
        label="Dismiss"
        onClick={() => writer.dismiss(failure)}
      />
    </div>
  ));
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
        aria-label={`Don't write it: ${titleOf(request.slug)}`}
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
        stage &&
        !saving && (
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
      {failures.length > 0 && (
        <div className="failures">
          <div>{failed}</div>
        </div>
      )}
      {(working || waiting.length > 0) && (
        <div className="writing" role="group" aria-label="Writing">
          {working}
          {waiting}
        </div>
      )}
    </>
  );
}
