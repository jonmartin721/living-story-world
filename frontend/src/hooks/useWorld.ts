import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { ChapterSummary, WorldDetail } from "../api/types";

const textKey = (slug: string, chapter: ChapterSummary) =>
  `${slug}/${chapter.filename}`;

/** Keeps the last ones that were opened, for going back and forth. */
const withText = (texts: Record<string, string>, key: string, text: string) =>
  Object.fromEntries([...Object.entries(texts).slice(-9), [key, text]]);

/** The open world, with the text of one chapter. */
export function useWorld(slug?: string, number?: number) {
  const [detail, setDetail] = useState<WorldDetail | null>(null);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const open = useRef(slug);
  open.current = slug;

  const reload = useCallback(
    /** With a chapter, its text is there as soon as the chapter is. */
    async (withChapter?: number) => {
      if (!slug) return;
      setError("");
      try {
        const next = await api.getWorld(slug);
        const chapter = next.chapters.find(
          (item) => item.number === withChapter,
        );
        const text =
          chapter && (await api.getChapterContent(slug, chapter.number));
        if (open.current !== slug) return;
        if (text)
          setTexts((all) => withText(all, textKey(slug, chapter), text.content));
        setDetail(next);
      } catch (reason) {
        if (open.current === slug) setError((reason as Error).message);
      }
    },
    [slug],
  );

  useEffect(() => {
    void reload();
    return () => {
      // It may have more chapters by the time it is opened again.
      setDetail(null);
      setError("");
    };
  }, [reload]);

  const world = detail && detail.config.slug === slug ? detail : null;
  const chapter = world?.chapters.find((item) => item.number === number);
  const key = slug && chapter ? textKey(slug, chapter) : "";
  const text = texts[key] as string | undefined;

  useEffect(() => {
    if (!slug || !chapter || text !== undefined) return;
    let left = false;
    setError("");
    api
      .getChapterContent(slug, chapter.number)
      .then(({ content }) => setTexts((all) => withText(all, key, content)))
      .catch((reason: Error) => !left && setError(reason.message));
    return () => {
      left = true;
    };
  }, [key, text]);

  return { world, text, error, reload, setWorld: setDetail };
}
