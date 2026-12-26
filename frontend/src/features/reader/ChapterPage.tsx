import { useLayoutEffect, useRef, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import type { ChapterSummary, SettingsResponse } from "../../api/types";
import { textStyle } from "./DisplayMenu";
import type { Picture } from "./PictureViewer";
import { useReadingPlace } from "./readingPlace";
import { storyBody } from "./storyText";

/** A chapter: its picture, its title, its text and what comes after it. */
export function ChapterPage({
  slug,
  chapter,
  text,
  live,
  start,
  find,
  settings,
  onPicture,
  children,
}: {
  slug: string;
  chapter: ChapterSummary;
  /** Undefined until it has loaded. */
  text?: string;
  /** The chapter is still being written. */
  live: boolean;
  /** How much of it was read, from 0 to 1. */
  start: number;
  find?: string;
  settings: SettingsResponse;
  onPicture: (picture: Picture) => void;
  children: ReactNode;
}) {
  const ready = !live && text !== undefined;
  const body = useRef<HTMLDivElement>(null);
  const label = `Illustration for ${chapter.title}`;
  const { scene } = chapter;

  // A picture that arrives above the text must not push it away from someone who is reading.
  const top = useRef<number | null>(null);
  useLayoutEffect(() => {
    const now = body.current!.getBoundingClientRect().top + window.scrollY;
    if (top.current !== null && window.scrollY > 60)
      window.scrollBy({ top: now - top.current, behavior: "instant" });
    top.current = now;
  }, [!!scene]);

  useReadingPlace({ slug, number: chapter.number, ready, start, find });

  return (
    <>
      {scene && (
        <button
          type="button"
          className="picture"
          aria-label={label}
          onClick={() => onPicture({ address: scene, label })}
        >
          <img src={scene} alt="" />
        </button>
      )}
      <article className={scene ? "chapter" : "chapter chapter--bare"}>
        <h1>{chapter.title}</h1>
        <div ref={body} className="read" style={textStyle(settings)}>
          <ReactMarkdown>{storyBody(text ?? "", chapter.title)}</ReactMarkdown>
        </div>
        {(ready || live) && children}
      </article>
    </>
  );
}
