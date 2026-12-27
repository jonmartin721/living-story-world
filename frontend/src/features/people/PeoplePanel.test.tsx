import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Character, WorldDetail } from "../../api/types";
import { chapter, detail } from "../../testing/samples";
import { PeoplePanel } from "./PeoplePanel";

const person = (name: string, changes: Partial<Character> = {}): Character => ({
  id: name.toLowerCase(),
  name,
  ...changes,
});
const world = (people: Character[]): WorldDetail => {
  const base = detail("harbor");
  return {
    ...base,
    chapters: [
      chapter(1, { characters_in_scene: ["Mara"] }),
      chapter(2, { characters_in_scene: ["Mara", "Bryn"] }),
      chapter(3, { characters_in_scene: ["Tomas"] }),
    ],
    state: {
      ...base.state,
      characters: Object.fromEntries(people.map((item) => [item.id, item])),
    },
  };
};
const cast = [
  person("Mara", { status: "gone from the harbor", portrait: "mara.png" }),
  person("Bryn", { looks: "a tall person", previous_portrait: "old.png" }),
  person("Tomas"),
  person("The Keeper"),
];

const show = (number: number, canDraw = true) => {
  const actions = {
    onDraw: vi.fn().mockResolvedValue(true),
    onPrevious: vi.fn(),
    onPicture: vi.fn(),
    onClose: vi.fn(),
  };
  const shown = world(cast);
  render(
    <PeoplePanel
      world={shown}
      chapter={shown.chapters[number - 1]}
      latest={number === 3}
      busy={false}
      canDraw={canDraw}
      {...actions}
    />,
  );
  return actions;
};
const names = () =>
  screen
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);

it("takes the keyboard along, since it covers the page on a phone", () => {
  show(2);
  expect(screen.getByRole("heading", { name: "People" })).toHaveFocus();
});

it("starts with the people of the chapter and doesn't give away who comes later", () => {
  show(2);
  expect(names()).toEqual(["Mara", "Bryn", "Not in this chapter", "The Keeper"]);
  expect(screen.queryByText("gone from the harbor")).toBeNull();
});

it("knows everyone and what became of them in the latest chapter", () => {
  show(3);
  expect(names()).toEqual([
    "Tomas",
    "Not in this chapter",
    "Mara",
    "Bryn",
    "The Keeper",
  ]);
  expect(screen.getByText("gone from the harbor")).toBeInTheDocument();
});

it("draws a portrait from edited looks", async () => {
  const { onDraw, onPrevious } = show(2);
  fireEvent.click(
    screen.getByRole("button", { name: "Previous portrait of Bryn" }),
  );
  expect(onPrevious).toHaveBeenCalledWith("bryn");
  fireEvent.click(
    screen.getByRole("button", { name: "Draw portrait of Bryn" }),
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Looks" }), {
    target: { value: "a tall person with red hair" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Draw" }));
  expect(onDraw).toHaveBeenCalledWith("bryn", "a tall person with red hair");
  await waitFor(() => expect(screen.queryByRole("textbox")).toBeNull());
});

it("keeps the edited looks when the drawing fails, and drops them with Escape", async () => {
  const { onDraw } = show(2);
  onDraw.mockResolvedValue(false);
  fireEvent.click(
    screen.getByRole("button", { name: "Draw portrait of Bryn" }),
  );
  const looks = screen.getByRole("textbox", { name: "Looks" });
  fireEvent.change(looks, { target: { value: "older" } });
  fireEvent.click(screen.getByRole("button", { name: "Draw" }));
  await waitFor(() => expect(onDraw).toHaveBeenCalled());
  expect(looks).toHaveValue("older");
  fireEvent.keyDown(looks, { key: "Escape" });
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("only shows portraits without a service for pictures", () => {
  const { onPicture } = show(2, false);
  expect(screen.queryByRole("button", { name: /portrait of Bryn/i })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Portrait of Mara" }));
  expect(onPicture).toHaveBeenCalledWith({
    address: "/worlds/harbor/media/portraits/mara.png",
    label: "Portrait of Mara",
  });
});
