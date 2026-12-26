import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Narrator } from "./narrator";

/** Reads one chapter aloud. shown is the chapter on the page, or null on other pages. */
export function useNarration(shown: string | null) {
  const [listening, setListening] = useState<{
    chapter: string;
    narrator: Narrator;
  } | null>(null);
  const narrator =
    listening && (shown === null || listening.chapter === shown)
      ? listening.narrator
      : null;

  useEffect(() => {
    if (!narrator) return;
    return () => {
      narrator.close();
      setListening((current) =>
        current?.narrator === narrator ? null : current,
      );
    };
  }, [narrator]);

  useEffect(() => {
    if (shown === null) narrator?.pause();
  }, [shown, narrator]);

  return {
    narrator,
    start(slug: string, filename: string) {
      const next = new Narrator({
        getParts: async () => (await api.getNarration(slug, filename)).parts,
        speak: (part) => api.speak(slug, filename, part),
      });
      setListening({ chapter: `${slug}/${filename}`, narrator: next });
      void next.open();
    },
    stop: () => setListening(null),
  };
}
