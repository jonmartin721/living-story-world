import { act, fireEvent, render } from "@testing-library/react";
import { api } from "../../api/client";
import { useReadingPlace } from "./readingPlace";

vi.mock("../../api/client");

type Props = Parameters<typeof useReadingPlace>[0];

function Chapter(props: Props) {
  useReadingPlace(props);
  return <div className="read">Text</div>;
}

// The text is 3000 pixels high and starts 400 pixels from the top of the page.
const HEIGHT = 3000;
const TOP = 400;
let scrolled = 0;

const chapter: Props = { slug: "harbor", number: 2, ready: true, start: 0 };
const scrollTo = (top: number) => {
  scrolled = top;
  fireEvent.scroll(window);
};
const line = window.innerHeight * 0.3;
const wait = (time: number) => act(() => vi.advanceTimersByTimeAsync(time));

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers();
  scrolled = 0;
  vi.mocked(api.saveReading).mockResolvedValue(undefined);
  vi.spyOn(window, "scrollY", "get").mockImplementation(() => scrolled);
  vi.mocked(window.scrollTo).mockImplementation((options) => {
    scrolled = (options as ScrollToOptions).top!;
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(
    () => new DOMRect(0, TOP - scrolled, 600, HEIGHT),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it("opens at the place where reading stopped", async () => {
  render(<Chapter {...chapter} start={0.5} />);
  await wait(0);
  expect(scrolled).toBe(TOP + HEIGHT / 2 - line);
  expect(api.saveReading).toHaveBeenCalledWith("harbor", 2, 0.5);
});

it("opens at the top for the first time", () => {
  scrolled = 900;
  render(<Chapter {...chapter} />);
  expect(scrolled).toBe(0);
});

it("saves the place once scrolling has stopped", async () => {
  render(<Chapter {...chapter} />);
  await wait(0);
  vi.mocked(api.saveReading).mockClear();
  scrollTo(1000);
  await wait(500);
  scrollTo(TOP + 750 - line);
  await wait(500);
  expect(api.saveReading).not.toHaveBeenCalled();
  await wait(500);
  expect(api.saveReading).toHaveBeenCalledExactlyOnceWith("harbor", 2, 0.25);
});

it("saves the place at once when the page is left", async () => {
  const { unmount } = render(<Chapter {...chapter} />);
  scrollTo(TOP + 1500 - line);
  unmount();
  await wait(0);
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 2, 0.5);
});

it("saves one place after another", async () => {
  let finish = () => {};
  const { rerender } = render(<Chapter {...chapter} />);
  await wait(0);
  vi.mocked(api.saveReading).mockReturnValueOnce(
    new Promise((resolve) => (finish = resolve)),
  );
  scrollTo(TOP + 1500 - line);
  rerender(<Chapter {...chapter} number={3} />);
  await wait(0);
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 2, 0.5);
  await act(async () => finish());
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 3, 0.5);
});

it("tries again to save a place that could not be saved", async () => {
  vi.mocked(api.saveReading).mockRejectedValueOnce(new Error("In use"));
  render(<Chapter {...chapter} />);
  await wait(0);
  fireEvent.scroll(window);
  await wait(1000);
  expect(api.saveReading).toHaveBeenCalledTimes(2);
});

it("counts a chapter as read when its last line is in view", async () => {
  render(<Chapter {...chapter} />);
  scrollTo(TOP + HEIGHT - window.innerHeight);
  await wait(1000);
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 2, 1);
});

it("leaves the place alone while a chapter is being written", async () => {
  const { rerender } = render(<Chapter {...chapter} ready={false} />);
  scrollTo(1000);
  await wait(1000);
  expect(api.saveReading).not.toHaveBeenCalled();
  // The finished chapter takes the place of the text without moving it.
  rerender(<Chapter {...chapter} />);
  expect(scrolled).toBe(1000);
});

it("shows the words that were searched for instead of the old place", () => {
  render(<Chapter {...chapter} start={0.5} find="text" />);
  expect(window.scrollTo).toHaveBeenCalledTimes(1);
  expect(window.scrollBy).toHaveBeenCalled();
});
