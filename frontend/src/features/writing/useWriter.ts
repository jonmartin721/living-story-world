import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { ServicesChanged } from "../../api/errors";
import type {
  ChapterOptions,
  FinishedChapter,
  Services,
  SettingsResponse,
} from "../../api/types";
import { useEventStream } from "../../hooks/useEventStream";
import { readSaved, save } from "../../shared/storage";
import { newlyAway, servicesOf } from "../settings/services";

const queueKey = "storyworld.queue";

export type WritingRequest = {
  slug: string;
  /** The chapter it writes. */
  number: number;
  /** The file of the latest chapter at the time. It has to be the same one still. */
  latest: string;
  /** The ones at the time. They can change while it waits. */
  options: ChapterOptions;
  /** The only ones it may go to. Unless given, they are those in Settings at the time. */
  services?: Services;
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

export type Failure = {
  slug: string;
  message: string;
  /** Missing when the chapter is there, but something is wrong with it. */
  request?: WritingRequest;
  /** What writes it after all. */
  action?: string;
  /** The text of a chapter that could not be saved. */
  unsaved?: string;
};

/** Writes one chapter at a time. Requests made meanwhile wait for their turn. */
export function useWriter({
  settings,
  waiting,
  onServices,
  onSaved,
  onFinished,
  onFailed,
}: {
  settings: SettingsResponse | null;
  /** Something else has to be done before the next chapter. */
  waiting: boolean;
  /** A chapter went to other services than those on the page. Without a picture, only what writes it is known. */
  onServices: (services: Partial<Services>) => void;
  /** The chapter can be read. Its picture may still be on its way. */
  onSaved: (slug: string, number: number) => Promise<void>;
  onFinished: (slug: string, chapter: FinishedChapter | null) => void;
  onFailed: (slug: string) => Promise<void>;
}) {
  const [job, setJob] = useState<Job | null>(null);
  const [starting, setStarting] = useState<WritingRequest | null>(null);
  // Kept when the page is loaded again, but not from before 3.2, which didn't say where they may go.
  const [queued, setQueued] = useState(() =>
    (
      readSaved<WritingRequest[]>(
        queueKey,
        Array.isArray,
        () => sessionStorage,
      ) ?? []
    ).filter(({ services }) => services?.text_provider),
  );
  useEffect(() => save(queueKey, queued, () => sessionStorage), [queued]);
  const [failures, setFailures] = useState<Failure[]>([]);
  const fail = (failure: Failure) => setFailures((all) => [...all, failure]);
  const [saved, setSaved] = useState(false);
  const [stoppedAt, setStoppedAt] = useState("");

  const stream = useEventStream(
    job && `/api/worlds/${job.slug}/chapters/stream/${job.id}`,
    {
      onComplete: async (chapter) => {
        const { slug } = job!;
        await onSaved(slug, chapter.number);
        setSaved(true);
        if (chapter.warning) fail({ slug, message: chapter.warning });
        setJob(null);
        onFinished(slug, chapter);
      },
      onError: async (message, unsaved) => {
        const { slug, request } = job!;
        await onFailed(slug);
        fail({ slug, message, request, unsaved });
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

  const send = (request: WritingRequest) => {
    const { slug, latest, number, services } = request;
    const options = { ...request.options, services };
    return request.kind === "next"
      ? api.startChapterGeneration(slug, latest, {
          ...options,
          choice_id: request.choice_id,
          own_choice: request.own_choice,
        })
      : api.rerollChapter(slug, latest, number, {
          ...options,
          change: request.change,
        });
  };

  const launch = async (request: WritingRequest) => {
    const { slug, number } = request;
    setStarting(request);
    setSaved(false);
    setStoppedAt("");
    try {
      let started;
      try {
        started = await send(request);
      } catch (reason) {
        if (!(reason instanceof ServicesChanged)) throw reason;
        const services = { ...request.services!, ...reason.services };
        const news = newlyAway(request.services!, services);
        request = { ...request, services };
        if (news) {
          const message = `Settings changed since you asked for this chapter. It would now be ${news}.`;
          fail({ slug, message, request, action: "Write it" });
          return;
        }
        started = await send(request);
      }
      setJob({ slug, id: started.job_id, number, request });
      const { text_provider, text_address } = request.services!;
      onServices(
        request.options.no_images
          ? { text_provider, text_address }
          : request.services!,
      );
    } catch (reason) {
      const { message } = reason as Error;
      fail({ slug, message, request });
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

  // What stopped one chapter would likely stop the next ones too.
  const blocked = failures.some(({ request }) => request);
  useEffect(() => {
    if (!queued.length || job || starting || waiting || blocked) return;
    const [next, ...later] = queued;
    setQueued(later);
    void launch(next);
  }, [queued, job, starting, waiting, blocked]);

  const current = job
    ? { slug: job.slug, number, saved, request: job.request }
    : starting && {
        slug: starting.slug,
        number: starting.number,
        saved: false,
        request: starting,
      };

  return {
    /** What is being written. Saved means only the picture is missing. */
    current,
    /** The chapter that was written last can be read. */
    saved,
    stage,
    draft: stream.draft,
    message: stream.error ?? stream.progress?.message ?? "Starting",
    stopping: !!stage && stoppedAt === stage,
    queued,
    failures,
    start(wanted: WritingRequest) {
      const request = {
        ...wanted,
        services:
          wanted.services ??
          (settings ? servicesOf(settings, wanted.options) : undefined),
      };
      setFailures((all) =>
        all.flatMap((failure) => {
          if (failure.slug !== request.slug) return [failure];
          // Its text would be lost, and the next one is different.
          return failure.unsaved ? [{ ...failure, request: undefined }] : [];
        }),
      );
      if (job || starting || waiting) setQueued((all) => [...all, request]);
      else void launch(request);
    },
    cancel: (request: WritingRequest) =>
      setQueued((all) => all.filter((item) => item !== request)),
    /** For a world that was deleted. */
    forget(slug: string) {
      setQueued((all) => all.filter((item) => item.slug !== slug));
      setFailures((all) => all.filter((item) => item.slug !== slug));
    },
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
        await api.stopChapterJob(
          job.slug,
          job.id,
          stage === "image" ? { picture: true } : { keep },
        );
      } catch (reason) {
        setStoppedAt("");
        throw reason;
      }
    },
    dismiss: (failure: Failure) =>
      setFailures((all) => all.filter((item) => item !== failure)),
  };
}

export type Writer = ReturnType<typeof useWriter>;
