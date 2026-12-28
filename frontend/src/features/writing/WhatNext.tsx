import { ArrowRight, ArrowUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChapterOptions, ChapterSummary } from "../../api/types";
import { isForPage } from "../../shared/keys";
import { readSaved, save } from "../../shared/storage";
import { Composer } from "./Composer";

export type Next = { choice_id?: string; own_choice?: string };

/** The end of the latest chapter: pick what happens next, or write it. */
export function WhatNext({
  slug,
  chapter,
  queued,
  options,
  canDraw,
  onOptions,
  onNext,
}: {
  slug: string;
  chapter: ChapterSummary;
  /** What was picked while something else is still being written. */
  queued?: Next;
  options: ChapterOptions;
  canDraw: boolean;
  onOptions: (options: ChapterOptions) => void;
  onNext: (next: Next) => void;
}) {
  const key = `storyworld.own.${slug}.${chapter.number}`;
  const [own, setOwn] = useState(
    () =>
      readSaved<string>(
        key,
        (value) => typeof value === "string",
        () => sessionStorage,
      ) ?? "",
  );
  const root = useRef<HTMLElement>(null);
  const { choices } = chapter;

  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      const choice = choices[Number(event.key) - 1];
      if (!choice || queued || !isForPage(event)) return;
      if (root.current!.closest("[inert]")) return;
      const box = root.current!.getBoundingClientRect();
      if (box.top < window.innerHeight && box.bottom >= 0)
        onNext({ choice_id: choice.id });
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  return (
    <section ref={root} className="next" aria-label="What happens next">
      {choices.map((choice) => (
        <button
          key={choice.id}
          type="button"
          className="choice"
          disabled={!!queued}
          aria-pressed={queued?.choice_id === choice.id}
          onClick={() => onNext({ choice_id: choice.id })}
        >
          <span>
            {choice.text}
            {choice.description && <small>{choice.description}</small>}
          </span>
          <ArrowRight />
        </button>
      ))}
      {!choices.length && (
        <button
          type="button"
          className="choice"
          disabled={!!queued}
          onClick={() => onNext({})}
        >
          <span>Write the next chapter</span>
          <ArrowRight />
        </button>
      )}
      <Composer
        label={
          choices.length ? "Or write what happens next" : "Write what happens next"
        }
        required
        value={own}
        onChange={(value) => {
          setOwn(value);
          save(key, value, () => sessionStorage);
        }}
        onSubmit={() => !queued && onNext({ own_choice: own.trim() })}
        options={options}
        canDraw={canDraw}
        onOptions={onOptions}
      >
        <button
          type="submit"
          className="send"
          aria-label="Write"
          title="Write"
          disabled={!own.trim() || !!queued}
        >
          <ArrowUp />
        </button>
      </Composer>
    </section>
  );
}
