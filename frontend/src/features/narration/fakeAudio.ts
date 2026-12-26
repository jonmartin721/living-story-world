/** Stands in for an audio element in tests. Every recording is ten seconds long. */
export class FakeAudio {
  static latest: FakeAudio;
  duration = 10;
  currentTime = 0;
  paused = true;
  ended = false;
  playbackRate = 1;
  defaultPlaybackRate = 1;
  onplay?: () => void;
  onpause?: () => void;
  onended?: () => void;
  ontimeupdate?: () => void;
  onloadedmetadata?: () => void;
  private url = "";

  get src() {
    return this.url;
  }
  set src(url: string) {
    this.url = url;
    this.currentTime = 0;
    this.paused = true;
    this.ended = false;
    queueMicrotask(() => this.onloadedmetadata?.());
  }
  removeAttribute() {
    this.url = "";
  }
  async play() {
    FakeAudio.latest = this;
    this.paused = false;
    this.onplay?.();
  }
  pause() {
    if (this.paused) return;
    this.paused = true;
    this.onpause?.();
  }
  playTo(seconds: number) {
    this.currentTime = seconds;
    if (seconds < this.duration) return this.ontimeupdate?.();
    this.paused = true;
    this.ended = true;
    this.onpause?.();
    this.onended?.();
  }
}
