import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { ChapterOptions, FinishedChapter } from "../../api/types";
import { useEventStream } from "../../hooks/useEventStream";

export type WritingRequest = {
  slug: string;
  /** The chapter it writes. */
  number: number;
} & (
  | { kind: "next"; choice_id?: string; own_choice?: string }
  | { kind: "rewrite"; change?: string }
);

type Job = {
  slug: string;
  id: string;
  number?: number;
  /** Unknown for a job that was found running. */
  request?: WritingRequest;
};

type Failure = { slug: string; message: string; request?: WritingRequest };

/** Writes one chapter at a time. A request made meanwhile waits for its turn. */
export function useWriter({
  options,
  onSaved,
  onFinished,
}: {
  options: ChapterOptions;
  /** The chapter can be read. Its picture may still be on its way. */
  onSaved: (slug: string, number: number) => Promise<void>;
  onFinished: (slug: string, chapter: FinishedChapter | null) => void;
}) {
  const [job, setJob] = useState<Job | null>(null);
  const [starting, setStarting] = useState<WritingRequest | null>(null);
  const [queued, setQueued] = useState<WritingRequest | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [saved, setSaved] = useState(false);
  const [stoppedAt, setStoppedAt] = useState("");

  const stream = useEventStream(
    job && `/api/worlds/${job.slug}/chapters/stream/${job.id}`,
    {
      onComplete: async (chapter) => {
        const { slug, request } = job!;
        await onSaved(slug, chapter.number);
        if (chapter.warning)
          setFailure({ slug, message: chapter.warning });
        setJob(null);
        onFinished(slug, chapter);
      },
      onError: (message) => {
        setFailure({ slug: job!.slug, message, request: job!.request });
        setJob(null);
      },
      onStopped: () => {
        setJob(null);
        onFinished(job!.slug, null);
      },
    },
  );
  const stage = job ? (stream.progress?.stage ?? "init") : "";
  const number = stream.progress?.number ?? job?.number;

  const launch = async (request: WritingRequest) => {
    const { slug } = request;
    setStarting(request);
    setFailure(null);
    setSaved(false);
    setStoppedAt("");
    try {
      const { job_id } =
        request.kind === "next"
          ? await api.startChapterGeneration(slug, {
              ...options,
              choice_id: request.choice_id,
              own_choice: request.own_choice,
            })
          : await api.rerollChapter(slug, request.number, {
              ...options,
              change: request.change,
            });
      setJob({ slug, id: job_id, number: request.number, request });
    } catch (reason) {
      setFailure({ slug, message: (reason as Error).message, request });
    } finally {
      setStarting(null);
    }
  };

  // The chapter is saved before its picture is drawn.
  const drawing = stage === "image" && number ? `${job!.id}/${number}` : "";
  const announced = useRef("");
  useEffect(() => {
    if (!drawing || announced.current === drawing) return;
    announced.current = drawing;
    void onSaved(job!.slug, number!).then(() => setSaved(true));
  }, [drawing]);

  useEffect(() => {
    if (!queued || job || starting) return;
    setQueued(null);
    void launch(queued);
  }, [queued, job, starting]);

  const current = job
    ? { slug: job.slug, number, saved, kind: job.request?.kind }
    : starting && { ...starting, saved: false };

  return {
    /** What is being written. Saved means only the picture is missing. */
    current,
    stage,
    draft: stream.draft,
    message: stream.error ?? stream.progress?.message ?? "Starting",
    stopping: !!stage && stoppedAt === stage,
    queued,
    failure,
    start(request: WritingRequest) {
      if (job || starting) setQueued(request);
      else void launch(request);
    },
    cancelQueued: () => setQueued(null),
    /** Follows a job that was started before this page was opened. */
    async attach(slug: string) {
      const found = await api.getCurrentChapterJob(slug);
      if (!found) return;
      setSaved(false);
      setJob(
        (running) =>
          running ?? {
            slug,
            id: found.job_id,
            number: found.progress?.number ?? undefined,
          },
      );
    },
    /** Ends the writing, or skips the picture of a saved chapter. */
    async stop(keep = false) {
      if (!job) return;
      setStoppedAt(stage);
      try {
        await api.stopChapterJob(job.slug, job.id, keep);
      } catch (reason) {
        setStoppedAt("");
        throw reason;
      }
    },
    dismiss: () => setFailure(null),
  };
}

export type Writer = ReturnType<typeof useWriter>;
