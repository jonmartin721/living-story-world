import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { api } from "../../api/client";
import type { SearchHit } from "../../api/types";
import { summary } from "../../testing/samples";
import { SearchDialog } from "./SearchDialog";

vi.mock("../../api/client");

const hit = (name: string, changes: Partial<SearchHit> = {}): SearchHit => ({
  kind: "chapter",
  slug: "harbor",
  world: "Harbor",
  name,
  chapter: 1,
  ...changes,
});
const show = () => {
  const onOpen = vi.fn();
  render(
    <SearchDialog
      worlds={[summary("Harbor"), summary("Forest")]}
      onOpen={onOpen}
      onClose={vi.fn()}
    />,
  );
  return onOpen;
};
const field = () => screen.getByRole("combobox");
const type = (value: string) =>
  fireEvent.change(field(), { target: { value } });
const selected = () => screen.getByRole("option", { selected: true });

beforeEach(() => vi.resetAllMocks());

it("offers the worlds before anything is typed", () => {
  const onOpen = show();
  expect(selected()).toHaveTextContent("Harbor");
  fireEvent.keyDown(field(), { key: "ArrowUp" });
  expect(selected()).toHaveTextContent("Forest");
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onOpen).toHaveBeenCalledWith(
    expect.objectContaining({ kind: "world", slug: "Forest" }),
    "",
  );
});

it("marks the words in what it found", async () => {
  vi.mocked(api.search).mockResolvedValue([
    hit("Low Tide", { kind: "text", passage: "The bell rang twice." }),
    hit("Bell Rock", { chapter: 2 }),
  ]);
  const onOpen = show();
  type(" bell ");
  expect(await screen.findByText("bell")).toHaveProperty("tagName", "MARK");
  expect(screen.getByText("Bell")).toHaveProperty("tagName", "MARK");
  expect(api.search).toHaveBeenCalledWith("bell");
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onOpen).toHaveBeenCalledWith(
    expect.objectContaining({ name: "Low Tide" }),
    "bell",
  );
});

it("marks words with curly quotes", async () => {
  vi.mocked(api.search).mockResolvedValue([hit("The Miller\u2019s Wife")]);
  show();
  type("miller's");
  expect(await screen.findByText("Miller\u2019s")).toHaveProperty(
    "tagName",
    "MARK",
  );
});

it("marks words with letters that become two in capitals", async () => {
  vi.mocked(api.search).mockResolvedValue([hit("Gro\u00dfe Stra\u00dfe 5")]);
  show();
  type("STRASSE");
  expect(await screen.findByText("Stra\u00dfe")).toHaveProperty(
    "tagName",
    "MARK",
  );
});

it("doesn't let a slow answer replace a newer one", async () => {
  vi.useFakeTimers();
  try {
    let answerFirst = (_: SearchHit[]) => {};
    vi.mocked(api.search)
      .mockReturnValueOnce(new Promise((resolve) => (answerFirst = resolve)))
      .mockResolvedValueOnce([hit("Bell Rock")]);
    show();
    type("be");
    await act(() => vi.advanceTimersByTimeAsync(200));
    type("bell");
    await act(() => vi.advanceTimersByTimeAsync(200));
    await act(async () => answerFirst([hit("Beach")]));
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(selected()).toHaveTextContent("Bell Rock");
  } finally {
    vi.useRealTimers();
  }
});

it("waits for the answer when Enter is pressed before it", async () => {
  vi.mocked(api.search).mockResolvedValueOnce([hit("Beach")]);
  const onOpen = show();
  type("be");
  await screen.findByText("ach");
  vi.mocked(api.search).mockResolvedValueOnce([hit("Bell Rock")]);
  type("bell");
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onOpen).not.toHaveBeenCalled();
  await waitFor(() =>
    expect(onOpen).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ name: "Bell Rock" }),
      "bell",
    ),
  );
  // What is still there from before can be clicked.
  type("bells");
  fireEvent.click(screen.getByRole("option"));
  expect(onOpen).toHaveBeenLastCalledWith(
    expect.objectContaining({ name: "Bell Rock" }),
    "bell",
  );
});

it("says when there is nothing, and when it couldn't look", async () => {
  vi.mocked(api.search).mockResolvedValueOnce([]);
  show();
  type("xyz");
  expect(await screen.findByText("Nothing found")).toBeInTheDocument();
  vi.mocked(api.search).mockRejectedValueOnce(new Error("Not answering"));
  type("xyzz");
  expect(await screen.findByRole("alert")).toHaveTextContent("Not answering");
});
