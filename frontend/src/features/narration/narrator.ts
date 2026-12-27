import type { NarrationPart, SpokenPart } from "../../api/types";

export type NarratorState = {
  /** Whether it plays, or will as soon as the speech server has answered. */
  playing: boolean;
  /** The speech server is still working on what comes next. */
  waiting: boolean;
  error: string;
  time: number;
  duration: number;
  /** The sentence being read, counted from the start of the chapter. */
  sentence: number;
};

type Source = {
  getParts: () => Promise<NarrationPart[]>;
  speak: (index: number) => Promise<SpokenPart>;
};
type Recording = SpokenPart & { duration: number };
type Position = { seconds: number } | { sentence: number };

// Used for the length of what has not been read yet, until some of it has been.
const USUAL_CHARACTERS_PER_SECOND = 17;
// About a minute. The rest of a chapter that is not listened to would keep the speech server busy.
const PARTS_AHEAD = 3;

const characters = (part: NarrationPart) => part.sentences.join(" ").length;

function readDuration(url: string) {
  return new Promise<number>((resolve, reject) => {
    const audio = new Audio();
    audio.preload = "metadata";
    audio.onloadedmetadata = () => resolve(audio.duration);
    audio.onerror = () =>
      reject(new Error("The recording could not be played."));
    audio.src = url;
  });
}

/** Plays a chapter part by part, and asks for the next parts while it plays. */
export class Narrator {
  private parts: NarrationPart[] = [];
  private recordings: (Recording | undefined)[] = [];
  private current = 0;
  /** Where to begin in the current part. Cleared once its recording is loaded. */
  private start: Position | null = { seconds: 0 };
  private playing = false;
  private speed = 1;
  private error = "";
  private closed = false;
  /** Goes up when the recordings are replaced, so late answers are ignored. */
  private take = 0;
  private askingFor: number | null = null;
  private loaded?: Recording;
  private listeners = new Set<() => void>();
  private state: NarratorState = this.read();

  constructor(
    private source: Source,
    private audio: HTMLAudioElement = new Audio(),
    private measure: (url: string) => Promise<number> = readDuration,
  ) {
    audio.ontimeupdate = this.publish;
    audio.onplay = () => this.setPlaying(true);
    // Also fires when headphones are unplugged. A part that ended is followed by the next one.
    audio.onpause = () => {
      if (!audio.ended && !this.start) this.setPlaying(false);
    };
    audio.onended = () => {
      if (this.current + 1 < this.parts.length) this.load(this.current + 1);
      else this.setPlaying(false);
    };
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  getState = () => this.state;
  getParts = () => this.parts;

  async open() {
    this.playing = true;
    this.publish();
    try {
      this.parts = await this.source.getParts();
      if (!this.parts.length)
        throw new Error("There is nothing to read aloud.");
    } catch (error) {
      this.fail(error);
      return;
    }
    if (!this.closed) this.load(0);
  }

  close() {
    this.closed = true;
    this.listeners.clear();
    this.audio.pause();
    this.audio.removeAttribute("src");
  }

  play() {
    this.playing = true;
    this.error = "";
    if (!this.parts.length) return void this.open();
    const recording = this.recordings[this.current];
    if (!recording) this.load(this.current, this.start ?? undefined);
    else if (this.audio.ended) this.load(0);
    else this.resume();
    this.publish();
    void this.readAhead();
  }

  pause() {
    this.playing = false;
    this.audio.pause();
    this.publish();
  }

  setSpeed(speed: number) {
    this.speed = speed;
    this.audio.defaultPlaybackRate = speed;
    this.audio.playbackRate = speed;
  }

  seek(seconds: number) {
    let index = 0;
    while (index < this.parts.length - 1 && seconds >= this.length(index))
      seconds -= this.length(index++);
    this.load(index, { seconds: Math.max(0, seconds) });
  }

  /** Goes to the next paragraph, or back to the start of this one or the one before. */
  skip(direction: 1 | -1) {
    const paragraph = this.parts[this.current]?.paragraph;
    if (paragraph === undefined) return;
    const first = (wanted: number) =>
      this.parts.findIndex((part) => part.paragraph === wanted);
    if (direction > 0) {
      const next = first(paragraph + 1);
      if (next > 0) this.load(next);
      return;
    }
    const start = first(paragraph);
    const read = this.state.time - this.before(start);
    this.load(read > 3 || !paragraph ? start : first(paragraph - 1));
  }

  /** Reads on from the same sentence in the voice that is set now. */
  changeVoice() {
    this.take++;
    this.recordings = [];
    if (!this.parts.length) return;
    if (this.audio.ended && !this.start) this.load(0);
    else
      this.load(this.current, {
        sentence: this.state.sentence - this.sentencesBefore(this.current),
      });
  }

  private setPlaying(playing: boolean) {
    this.playing = playing;
    this.publish();
  }

  private load(index: number, start: Position = { seconds: 0 }) {
    this.current = index;
    this.start = start;
    this.error = "";
    const recording = this.recordings[index];
    if (!recording) {
      this.audio.pause();
    } else {
      if (this.loaded !== recording) this.audio.src = recording.audio;
      this.loaded = recording;
      this.audio.currentTime =
        "seconds" in start
          ? Math.min(start.seconds, recording.duration)
          : this.starts(index)[start.sentence];
      this.start = null;
      if (this.playing) this.resume();
    }
    this.publish();
    void this.readAhead();
  }

  private resume() {
    this.audio.play().catch((error: Error) => {
      // Some browsers only play right after a click, and then Play has to be clicked again.
      if (error.name === "NotAllowedError") this.setPlaying(false);
      // Loading another part interrupts the one before.
      else if (error.name !== "AbortError") {
        // Its file is gone or broken, so Play asks for it again.
        this.start = { seconds: this.audio.currentTime };
        this.recordings[this.current] = this.loaded = undefined;
        this.fail(new Error("The recording could not be played."));
      }
    });
  }

  private async readAhead() {
    const take = this.take;
    // One request at a time, because a speech server reads one text at a time.
    if (this.askingFor === take) return;
    this.askingFor = take;
    try {
      while (!this.closed && take === this.take) {
        let index = this.current;
        while (this.recordings[index]) index++;
        const last = this.current + (this.playing ? PARTS_AHEAD : 0);
        if (index > last || index >= this.parts.length) break;
        const spoken = await this.source.speak(index);
        const duration = await this.measure(spoken.audio);
        if (this.closed || take !== this.take) return;
        this.recordings[index] = { ...spoken, duration };
        if (index === this.current && this.start) this.load(index, this.start);
        else this.publish();
      }
    } catch (error) {
      // A part further on is asked for again once it is reached.
      if (take === this.take && !this.recordings[this.current])
        this.fail(error);
    } finally {
      if (this.askingFor === take) this.askingFor = null;
    }
  }

  private fail(error: unknown) {
    if (this.closed) return;
    this.error = (error as Error).message;
    this.playing = false;
    this.publish();
  }

  private length(index: number) {
    const known = this.recordings[index]?.duration;
    if (known !== undefined) return known;
    let read = 0;
    let seconds = 0;
    this.recordings.forEach((recording, other) => {
      if (!recording) return;
      read += characters(this.parts[other]);
      seconds += recording.duration;
    });
    const speed = seconds ? read / seconds : USUAL_CHARACTERS_PER_SECOND;
    return characters(this.parts[index]) / speed;
  }

  private before(index: number) {
    let seconds = 0;
    for (let other = 0; other < index; other++) seconds += this.length(other);
    return seconds;
  }

  private sentencesBefore(index: number) {
    return this.parts
      .slice(0, index)
      .reduce((total, part) => total + part.sentences.length, 0);
  }

  /** The second each sentence of a part starts at. Estimated when the server does not say. */
  private starts(index: number) {
    const timed = this.recordings[index]?.starts;
    if (timed) return timed;
    const part = this.parts[index];
    const speed = characters(part) / this.length(index);
    let read = 0;
    return part.sentences.map((sentence) => {
      const start = read / speed;
      read += sentence.length + 1;
      return start;
    });
  }

  private read(): NarratorState {
    const waiting = !this.recordings[this.current] && !this.error;
    if (!this.parts.length)
      return {
        playing: this.playing,
        waiting,
        error: this.error,
        time: 0,
        duration: 0,
        sentence: 0,
      };
    const starts = this.starts(this.current);
    let seconds = this.audio.currentTime;
    if (this.start)
      seconds =
        "seconds" in this.start
          ? this.start.seconds
          : starts[this.start.sentence];
    // A little early, because the time is only reported four times a second.
    const sentence =
      starts.filter((start) => start <= seconds + 0.15).length - 1;
    return {
      playing: this.playing,
      waiting,
      error: this.error,
      time: this.before(this.current) + seconds,
      duration: this.before(this.parts.length),
      sentence: this.sentencesBefore(this.current) + Math.max(0, sentence),
    };
  }

  private publish = () => {
    if (this.closed) return;
    this.state = this.read();
    this.listeners.forEach((listener) => listener());
  };
}
