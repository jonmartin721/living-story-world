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

it("opens at the place where reading stopped", () => {
  render(<Chapter {...chapter} start={0.5} />);
  expect(scrolled).toBe(TOP + HEIGHT / 2 - line);
  expect(api.saveReading).toHaveBeenCalledWith("harbor", 2, 0.5);
});

it("opens at the top for the first time", () => {
  scrolled = 900;
  render(<Chapter {...chapter} />);
  expect(scrolled).toBe(0);
});

it("saves the place once scrolling has stopped", () => {
  render(<Chapter {...chapter} />);
  vi.mocked(api.saveReading).mockClear();
  scrollTo(1000);
  scrollTo(TOP + 750 - line);
  expect(api.saveReading).not.toHaveBeenCalled();
  act(() => vi.advanceTimersByTime(1000));
  expect(api.saveReading).toHaveBeenCalledExactlyOnceWith("harbor", 2, 0.25);
});

it("saves the place at once when the page is left", () => {
  const { unmount } = render(<Chapter {...chapter} />);
  scrollTo(TOP + 1500 - line);
  unmount();
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 2, 0.5);
});

it("counts a chapter as read when its last line is in view", () => {
  render(<Chapter {...chapter} />);
  scrollTo(TOP + HEIGHT - window.innerHeight);
  act(() => vi.advanceTimersByTime(1000));
  expect(api.saveReading).toHaveBeenLastCalledWith("harbor", 2, 1);
});

it("leaves the place alone while a chapter is being written", () => {
  const { rerender } = render(<Chapter {...chapter} ready={false} />);
  scrollTo(1000);
  act(() => vi.advanceTimersByTime(1000));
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
