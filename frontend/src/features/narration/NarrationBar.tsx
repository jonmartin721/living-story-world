import {
  type Ref,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { api } from "../../api/client";
import type { SettingsResponse, Voice } from "../../api/types";
import type { Narrator } from "./narrator";
import { findSentences, markSentence } from "./sentences";
import { VoiceSelect } from "./VoiceSelect";

const speeds = [0.75, 1, 1.25, 1.5, 1.75, 2];
const speedStorageKey = "storyworld.narrationSpeed";

function savedSpeed() {
  try {
    const speed = Number(localStorage.getItem(speedStorageKey));
    if (speeds.includes(speed)) return speed;
  } catch {
    /* Storage may be unavailable in private browsing. */
  }
  return 1;
}

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

const icons = {
  play: "M8 5l11 7-11 7z",
  pause: "M7 5h4v14H7zM13 5h4v14h-4z",
  back: "M6 6h2v12H6zM19 6v12l-9-6z",
  forward: "M16 6h2v12h-2zM5 6l9 6-9 6z",
  close:
    "M6.4 5L12 10.6 17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6 10.6 12 5 6.4z",
};

function IconButton({
  icon,
  label,
  className = "",
  buttonRef,
  onClick,
}: {
  icon: keyof typeof icons;
  label: string;
  className?: string;
  buttonRef?: Ref<HTMLButtonElement>;
  onClick: () => void;
}) {
  return (
    <button
      ref={buttonRef}
      type="button"
      className={`narration__button ${className}`}
      aria-label={label}
      title={label}
      onClick={onClick}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d={icons[icon]} />
      </svg>
    </button>
  );
}

export function NarrationBar({
  narrator,
  title,
  settings,
  onVoice,
  onSettings,
  onClose,
}: {
  narrator: Narrator;
  title: string;
  settings: SettingsResponse;
  onVoice: (voice: string) => void;
  onSettings: () => void;
  onClose: () => void;
}) {
  const state = useSyncExternalStore(narrator.subscribe, narrator.getState);
  const [speed, setSpeed] = useState(savedSpeed);
  const [voices, setVoices] = useState<Voice[]>([]);
  const previous = useRef<Range | undefined>(undefined);
  const playButton = useRef<HTMLButtonElement>(null);
  const parts = narrator.getParts();
  const failed = !!state.error;

  // The button that opened the player is gone.
  useEffect(() => playButton.current?.focus({ preventScroll: true }), []);

  useEffect(() => {
    narrator.setSpeed(speed);
    try {
      localStorage.setItem(speedStorageKey, String(speed));
    } catch {
      /* The speed still works without storage. */
    }
  }, [narrator, speed]);

  useEffect(() => {
    if (failed) return;
    void api
      .checkSpeech(settings.speech_base_url)
      .then((server) => setVoices(server.voices))
      // The player itself reports a server that is not answering.
      .catch(() => setVoices([]));
  }, [settings.speech_base_url, failed]);

  useEffect(() => {
    if (!parts.length) return;
    const body = document.querySelector(".reader__body");
    // Looked up again for each sentence, because React may have replaced the text.
    const range =
      body &&
      findSentences(
        body,
        parts.flatMap((part) => part.sentences),
      )[state.sentence];
    markSentence(range || undefined);
    if (range) followSentence(range, previous.current);
    previous.current = range || undefined;
  }, [parts, state.sentence]);
  useEffect(() => () => markSentence(undefined), []);

  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const { mediaSession } = navigator;
    const actions: [MediaSessionAction, () => void][] = [
      ["play", () => narrator.play()],
      ["pause", () => narrator.pause()],
      ["previoustrack", () => narrator.skip(-1)],
      ["nexttrack", () => narrator.skip(1)],
    ];
    if ("MediaMetadata" in window)
      mediaSession.metadata = new MediaMetadata({ title });
    actions.forEach(([action, run]) =>
      mediaSession.setActionHandler(action, run),
    );
    return () => {
      mediaSession.metadata = null;
      actions.forEach(([action]) =>
        mediaSession.setActionHandler(action, null),
      );
    };
  }, [narrator, title]);

  const time = Math.min(state.time, state.duration);
  return (
    <section className="narration" aria-label="Narration">
      <IconButton
        icon="back"
        label="Previous paragraph"
        className="narration__wide"
        onClick={() => narrator.skip(-1)}
      />
      <IconButton
        buttonRef={playButton}
        icon={state.playing ? "pause" : "play"}
        label={state.playing ? "Pause" : "Play"}
        className={`narration__play ${state.playing && state.waiting ? "narration__play--waiting" : ""}`}
        onClick={() => (state.playing ? narrator.pause() : narrator.play())}
      />
      <IconButton
        icon="forward"
        label="Next paragraph"
        className="narration__wide"
        onClick={() => narrator.skip(1)}
      />
      {state.error ? (
        <p className="narration__error" role="alert">
          {state.error}{" "}
          <button type="button" className="text-button" onClick={onSettings}>
            Settings
          </button>
        </p>
      ) : (
        <>
          <span className="narration__time">{clock(time)}</span>
          <input
            type="range"
            min={0}
            max={Math.max(1, Math.round(state.duration))}
            value={Math.round(time)}
            disabled={!state.duration}
            aria-label="Position in the chapter"
            aria-valuetext={`${clock(time)} of ${clock(state.duration)}`}
            style={{
              ["--played" as string]: `${(100 * time) / Math.max(1, state.duration)}%`,
            }}
            onChange={(event) => narrator.seek(Number(event.target.value))}
          />
          <span className="narration__time">{clock(state.duration)}</span>
          {!!voices.length && (
            <VoiceSelect
              className="narration__wide"
              aria-label="Voice"
              voices={voices}
              value={settings.speech_voice}
              onChange={onVoice}
            />
          )}
          <select
            aria-label="Speed"
            value={speed}
            onChange={(event) => setSpeed(Number(event.target.value))}
          >
            {speeds.map((value) => (
              <option key={value} value={value}>
                {value}x
              </option>
            ))}
          </select>
        </>
      )}
      <IconButton icon="close" label="Stop listening" onClick={onClose} />
    </section>
  );
}

/** Keeps the sentence being read in view, unless the reader has scrolled somewhere else. */
function followSentence(range: Range, previous: Range | undefined) {
  const box = range.getBoundingClientRect();
  // Leaves room for the page header above, and the player and writing progress below.
  if (box.top >= 80 && box.bottom <= window.innerHeight * 0.75) return;
  const last = previous?.getBoundingClientRect();
  if (last && (last.bottom < 0 || last.top > window.innerHeight)) return;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollBy({
    top: box.top - window.innerHeight * 0.25,
    behavior: still ? "instant" : "smooth",
  });
}
