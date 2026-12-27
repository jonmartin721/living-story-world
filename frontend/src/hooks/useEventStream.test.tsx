import { act, render, screen, waitFor } from "@testing-library/react";
import { FakeStream } from "../testing/fakeStream";
import { useEventStream } from "./useEventStream";

function Harness({
  label,
  onComplete,
  onError,
  onStopped,
}: {
  label: string;
  onStopped?: () => void;
  onComplete?: (chapter: { title: string }) => void;
  onError?: (message: string) => void;
}) {
  const state = useEventStream("/stream/test", {
    onComplete,
    onError,
    onStopped,
  });

  return (
    <div>
      <span>{label}</span>
      <span>{state.progress?.message ?? "idle"}</span>
      <span>{state.status}</span>
      <p data-testid="draft">{state.draft}</p>
    </div>
  );
}

describe("useEventStream", () => {
  beforeEach(() => {
    FakeStream.all = [];
    vi.stubGlobal("EventSource", FakeStream);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("handles chapter generation progress and completion", async () => {
    const onComplete = vi.fn();
    render(<Harness label="generation" onComplete={onComplete} />);

    const source = FakeStream.all[0];
    act(() => {
      source.emit("progress", { stage: "text", percent: 45, message: "Writing..." });
      source.emit("complete", { title: "Done" });
    });

    await waitFor(() => expect(screen.getByText("Writing...")).toBeInTheDocument());
    await waitFor(() => expect(onComplete).toHaveBeenCalledWith({ title: "Done" }));
  });

  it("collects the text of the chapter and reports a stop", async () => {
    const onStopped = vi.fn();
    render(<Harness label="draft" onStopped={onStopped} />);
    const source = FakeStream.all[0];
    act(() => {
      source.emit("draft", { text: "The ", append: true });
      source.emit("draft", { text: "tide 🌊", append: true });
      source.emit("progress", { stage: "text", percent: 45, message: "2 words" });
    });
    expect(screen.getByTestId("draft")).toHaveTextContent("The tide 🌊");
    act(() => source.emit("draft", { text: "A new start", append: false }));
    expect(screen.getByTestId("draft")).toHaveTextContent("A new start");
    act(() => source.emit("stopped", {}));
    expect(onStopped).toHaveBeenCalledTimes(1);
  });

  it("handles reroll progress errors", async () => {
    const onError = vi.fn();
    render(<Harness label="reroll" onError={onError} />);

    const source = FakeStream.all[0];
    act(() => {
      source.emit("progress", { stage: "image", percent: 92, message: "Rerolling..." });
      source.emit("error", { error: "Reroll failed" });
    });

    await waitFor(() => expect(screen.getByText("Rerolling...")).toBeInTheDocument());
    await waitFor(() => expect(onError).toHaveBeenCalledWith("Reroll failed", undefined));
  });

  it("recovers completion from job status after a transport failure", async () => {
    const onError = vi.fn();
    const onComplete = vi.fn();
    const fetchStatus = vi.fn().mockResolvedValue({ ok: true, status: 200,
      json: async () => ({ status: "complete", chapter: { title: "Recovered" } }) });
    vi.stubGlobal("fetch", fetchStatus);
    render(<Harness label="transport" onError={onError} onComplete={onComplete} />);
    act(() => {
      FakeStream.all[0].loseConnection();
      FakeStream.all[0].onerror?.();
    });
    await waitFor(() => expect(onComplete).toHaveBeenCalledWith({ title: "Recovered" }));
    expect(onError).not.toHaveBeenCalled();
    expect(fetchStatus).toHaveBeenCalledTimes(1);
    expect(fetchStatus).toHaveBeenCalledWith("/jobs/test", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  });

  it("reports expired jobs without starting another generation", async () => {
    const onError = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 404 }));
    render(<Harness label="expired" onError={onError} />);
    act(() => FakeStream.all[0].loseConnection());
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining("no longer available"), undefined));
  });

  it("cancels status recovery when unmounted", async () => {
    const onComplete = vi.fn();
    let resolve!: (value: unknown) => void;
    const fetchStatus = vi.fn().mockReturnValue(new Promise((done) => { resolve = done; }));
    vi.stubGlobal("fetch", fetchStatus);
    const { unmount } = render(<Harness label="pending" onComplete={onComplete} />);
    act(() => FakeStream.all[0].loseConnection());
    const signal = fetchStatus.mock.calls[0][1].signal;
    unmount();
    await act(async () => resolve({ status: 200, ok: true, json: async () => ({ status: "complete", chapter: { title: "Late" } }) }));
    expect(signal.aborted).toBe(true);
    expect(onComplete).not.toHaveBeenCalled();
  });
});
