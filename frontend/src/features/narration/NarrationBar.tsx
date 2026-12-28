import {
  Pause,
  Play,
  SkipBack,
  SkipForward,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api } from "../../api/client";
import type { SettingsResponse, Voice } from "../../api/types";
import { IconButton } from "../../components/IconButton";
import { Popover } from "../../components/Popover";
import { readSaved, save } from "../../shared/storage";
import type { Narrator } from "./narrator";
import { findSentences, mark } from "./sentences";
import { VoiceSelect } from "./VoiceSelect";

const speeds = [0.75, 1, 1.25, 1.5, 1.75, 2];
const speedKey = "storyworld.narrationSpeed";

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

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
  const [speed, setSpeed] = useState(
    () =>
      readSaved<number>(speedKey, (value) => speeds.includes(value as number)) ??
      1,
  );
  const [voices, setVoices] = useState<Voice[]>([]);
  const previous = useRef<Range | undefined>(undefined);
  const playButton = useRef<HTMLButtonElement>(null);
  const parts = narrator.getParts();
  const failed = !!state.error;

  // The other controls of the player are beside this button.
  useEffect(() => playButton.current?.focus({ preventScroll: true }), []);

  useEffect(() => {
    narrator.setSpeed(speed);
    save(speedKey, speed);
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
    const body = document.querySelector(".read");
    // Looked up again for each sentence, because React may have replaced the text.
    const range =
      body &&
      findSentences(
        body,
        parts.flatMap((part) => part.sentences),
      )[state.sentence];
    mark("narration", range || undefined);
    if (range) followSentence(range, previous.current);
    previous.current = range || undefined;
  }, [parts, state.sentence]);
  useEffect(() => () => mark("narration", undefined), []);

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
  const voice = !!voices.length && (
    <VoiceSelect
      aria-label="Voice"
      voices={voices}
      value={settings.speech_voice}
      onChange={onVoice}
    />
  );
  const speedSelect = (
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
  );
  return (
    <section className="narration" aria-label="Narration">
      <IconButton
        icon={SkipBack}
        label="Previous paragraph"
        className="narration__wide"
        onClick={() => narrator.skip(-1)}
      />
      <IconButton
        ref={playButton}
        icon={state.playing ? Pause : Play}
        label={state.playing ? "Pause" : "Play"}
        className={`narration__play ${state.playing && state.waiting ? "narration__play--waiting" : ""}`}
        onClick={() => (state.playing ? narrator.pause() : narrator.play())}
      />
      <IconButton
        icon={SkipForward}
        label="Next paragraph"
        className="narration__wide"
        onClick={() => narrator.skip(1)}
      />
      {state.error ? (
        <p className="narration__error" role="alert">
          {state.error}{" "}
          <button type="button" className="link" onClick={onSettings}>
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
          <span className="narration__wide narration__choices">
            {voice}
            {speedSelect}
          </span>
          {/* On a phone there is no room for all of it. */}
          <Popover
            label="Voice, speed and paragraphs"
            className="popover--up popover--end narration__more"
            button={<SlidersHorizontal />}
          >
            {() => (
              <div className="menu">
                <button type="button" onClick={() => narrator.skip(-1)}>
                  <SkipBack />
                  Previous paragraph
                </button>
                <button type="button" onClick={() => narrator.skip(1)}>
                  <SkipForward />
                  Next paragraph
                </button>
                {voice && <label>Voice {voice}</label>}
                <label>Speed {speedSelect}</label>
              </div>
            )}
          </Popover>
        </>
      )}
      <IconButton icon={X} label="Stop listening" onClick={onClose} />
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
