/** Stands in for the connection that reports on a chapter being written. */
export class FakeStream {
  static all: FakeStream[] = [];
  onerror: (() => void) | null = null;
  private listeners: [string, (event: Event) => void][] = [];

  constructor(readonly url: string) {
    FakeStream.all.push(this);
  }

  static get latest() {
    return FakeStream.all[FakeStream.all.length - 1];
  }

  addEventListener(type: string, listener: (event: Event) => void) {
    this.listeners.push([type, listener]);
  }

  emit(type: string, data: unknown) {
    this.dispatch(type, new MessageEvent(type, { data: JSON.stringify(data) }));
  }

  loseConnection() {
    this.dispatch("error", new Event("error"));
  }

  close() {}

  private dispatch(type: string, event: Event) {
    this.listeners.forEach(([wanted, run]) => wanted === type && run(event));
  }
}
