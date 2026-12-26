import { useEffect, useLayoutEffect, useRef } from "react";
import { api } from "../../api/client";
import { findPassage, mark } from "../narration/sentences";

// The place is the line at this height of the window.
const LINE = 0.3;

const storyText = () => document.querySelector(".read");

function currentPlace() {
  const box = storyText()?.getBoundingClientRect();
  if (!box?.height) return 0;
  // Seeing the last line is enough, because the page can't always be scrolled further.
  if (box.bottom <= window.innerHeight) return 1;
  const place = (window.innerHeight * LINE - box.top) / box.height;
  return Math.round(1000 * Math.min(1, Math.max(0, place))) / 1000;
}

function showPlace(place: number) {
  const box = storyText()?.getBoundingClientRect();
  const top = box
    ? window.scrollY + box.top + box.height * place - window.innerHeight * LINE
    : 0;
  window.scrollTo({ top: place ? top : 0, behavior: "instant" });
}

let saving: Promise<unknown> = Promise.resolve();
/** Resolves once the latest place is saved. */
export const placeSaved = () => saving;

/** Opens a chapter where reading stopped, and remembers how far it goes from there. */
export function useReadingPlace({
  slug,
  number,
  ready,
  start,
  find,
}: {
  slug: string;
  /** 0 before the first chapter. */
  number: number;
  /** The chapter is saved and its text is on the page. */
  ready: boolean;
  start: number;
  find?: string;
}) {
  // Later changes to the place are the reader's own.
  const startAt = useRef(start);
  startAt.current = start;

  useLayoutEffect(
    () => void window.scrollTo({ top: 0, behavior: "instant" }),
    [],
  );

  useEffect(() => {
    if (!ready) return;
    if (startAt.current && !find) showPlace(startAt.current);
    let place = number ? currentPlace() : 0;
    let sent = -1;
    const send = () => {
      if (place === sent) return;
      const now = place;
      sent = now;
      // One after another, so that an older place never arrives last.
      saving = saving
        .then(() => api.saveReading(slug, number, now))
        .catch(() => {
          if (sent === now) sent = -1;
        });
    };
    send();
    let timer: ReturnType<typeof setTimeout>;
    const later = () => {
      if (number) place = currentPlace();
      clearTimeout(timer);
      timer = setTimeout(send, 800);
    };
    const hidden = () => {
      if (document.visibilityState === "hidden") send();
    };
    window.addEventListener("scroll", later, { passive: true });
    document.addEventListener("visibilitychange", hidden);
    return () => {
      clearTimeout(timer);
      send();
      window.removeEventListener("scroll", later);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [slug, number, ready]);

  useEffect(() => {
    if (!ready || !find) return;
    const range = findPassage(storyText()!, find);
    if (!range) return;
    mark("found", range);
    const { top } = range.getBoundingClientRect();
    window.scrollBy({ top: top - window.innerHeight * LINE, behavior: "instant" });
    return () => mark("found", undefined);
  }, [slug, number, ready, find]);
}
