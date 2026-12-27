import { useEffect, useRef, useState } from "react";
import type { ChapterJobStatus, FinishedChapter, JobProgress } from "../api/types";

type StreamState = {
  status: "idle" | "streaming" | "reconnecting" | "complete" | "error";
  progress: JobProgress | null;
  /** The chapter's text as far as it has been written. */
  draft: string;
  error: string | null;
};

const idle: StreamState = {
  status: "idle",
  progress: null,
  draft: "",
  error: null,
};

type StreamOptions = {
  onComplete?: (chapter: FinishedChapter) => void | Promise<void>;
  /** unsaved is the text of a chapter that could not be saved. */
  onError?: (message: string, unsaved?: string) => void;
  onStopped?: () => void;
};

function readEventData(event: Event): string | null {
  const maybeMessage = event as Partial<MessageEvent<string>>;
  return typeof maybeMessage.data === "string" ? maybeMessage.data : null;
}

export function useEventStream(path: string | null, options: StreamOptions = {}) {
  const onCompleteRef = useRef(options.onComplete);
  const onErrorRef = useRef(options.onError);
  const onStoppedRef = useRef(options.onStopped);
  const [state, setState] = useState<StreamState>(idle);

  useEffect(() => {
    onCompleteRef.current = options.onComplete;
    onErrorRef.current = options.onError;
    onStoppedRef.current = options.onStopped;
  }, [options.onComplete, options.onError, options.onStopped]);

  useEffect(() => {
    if (!path) {
      setState(idle);
      return;
    }

    const source = new EventSource(path);
    let settled = false;
    let polling = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const controller = new AbortController();
    setState({ ...idle, status: "streaming" });

    const closeWithError = (message: string, unsaved?: string | null) => {
      if (settled) {
        return;
      }
      settled = true;
      onErrorRef.current?.(message, unsaved ?? undefined);
      setState((previous) => ({ ...previous, status: "error", error: message }));
      source.close();
    };

    source.addEventListener("progress", (event) => {
      const progress = JSON.parse((event as MessageEvent<string>).data) as JobProgress;
      setState((previous) => ({
        ...previous,
        status: "streaming",
        progress,
        error: null,
      }));
    });

    source.addEventListener("draft", (event) => {
      const { text, append } = JSON.parse(
        (event as MessageEvent<string>).data,
      ) as { text: string; append: boolean };
      setState((previous) => ({
        ...previous,
        draft: append ? previous.draft + text : text,
      }));
    });

    const stopped = () => {
      if (settled) return;
      settled = true;
      source.close();
      onStoppedRef.current?.();
    };
    source.addEventListener("stopped", stopped);

    const complete = (chapter: FinishedChapter) => {
      if (settled) return;
      settled = true;
      void onCompleteRef.current?.(chapter);
      setState((previous) => ({ ...previous, status: "complete", error: null }));
      source.close();
    };

    const pollStatus = async () => {
      try {
        const response = await fetch(path.replace("/stream/", "/jobs/"), { signal: controller.signal });
        if (settled) return;
        if (response.status === 404) {
          closeWithError("This job is no longer available. Reload the world to check its latest chapter.");
          return;
        }
        if (!response.ok) throw new Error("Status unavailable");
        const job = await response.json() as ChapterJobStatus;
        if (settled) return;
        if (job.status === "complete" && job.chapter) { complete(job.chapter); return; }
        if (job.status === "error") { closeWithError(job.error ?? "Chapter generation failed.", job.unsaved); return; }
        if (job.status === "stopped") { stopped(); return; }
        setState({ status: "reconnecting", progress: job.progress, draft: job.text, error: null });
      } catch {
        if (settled || controller.signal.aborted) return;
        setState((previous) => ({ ...previous, status: "reconnecting", error: "Connection lost. Retrying job status..." }));
      }
      if (!settled) timer = setTimeout(() => void pollStatus(), 2000);
    };

    const recoverConnection = () => {
      if (settled || polling) return;
      polling = true;
      source.close();
      setState((previous) => ({ ...previous, status: "reconnecting", error: "Connection lost. Checking job status..." }));
      void pollStatus();
    };

    source.addEventListener("complete", (event) => {
      const chapter = JSON.parse((event as MessageEvent<string>).data) as FinishedChapter;
      complete(chapter);
    });

    source.addEventListener("error", (event) => {
      const data = readEventData(event);
      if (!data) {
        recoverConnection();
        return;
      }

      try {
        const payload = JSON.parse(data) as { error?: string; unsaved?: string | null };
        closeWithError(payload.error ?? "Connection lost while streaming progress.", payload.unsaved);
      } catch {
        closeWithError("Connection lost while streaming progress.");
      }
    });

    source.onerror = recoverConnection;

    return () => {
      settled = true;
      source.close();
      controller.abort();
      clearTimeout(timer);
    };
  }, [path]);

  return state;
}
