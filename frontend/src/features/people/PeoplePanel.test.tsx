import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { Character, WorldDetail } from "../../api/types";
import { leave } from "../../hooks/useRoute";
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
      chapter(3, { characters_in_scene: ["Tomas"], summary: "Tomas rows." }),
    ],
    state: {
      ...base.state,
      characters: Object.fromEntries(people.map((item) => [item.id, item])),
      locations: {
        mill: { id: "mill", name: "The Mill", description: "By the river" },
      },
    },
  };
};
const cast = [
  person("Mara", {
    description: "A pilot",
    status: "gone from the harbor",
    last_seen: 2,
    portrait: "mara.png",
  }),
  person("Bryn", { looks: "a tall person", previous_portrait: "old.png" }),
  person("Tomas", { other_names: ["Tomas", "The Boy", "Tom"] }),
  person("The Keeper"),
];

const show = (number: number, canDraw = true) => {
  const actions = {
    onDraw: vi.fn().mockResolvedValue(true),
    onPrevious: vi.fn(),
    onPicture: vi.fn(),
    onCorrect: vi.fn().mockResolvedValue(true),
    onJoin: vi.fn(),
    onForget: vi.fn(),
    onSummary: vi.fn().mockResolvedValue(true),
    onClose: vi.fn(),
  };
  const panel = (people: Character[], number: number) => {
    const shown = world(people);
    return (
      <PeoplePanel
        world={shown}
        chapter={shown.chapters[number - 1]}
        latest={number === 3}
        busy={false}
        canDraw={canDraw}
        {...actions}
      />
    );
  };
  const { rerender } = render(panel(cast, number));
  const remove = async (_: string, id: string) => {
    rerender(
      panel(
        cast.filter((item) => item.id !== id),
        number,
      ),
    );
    return true;
  };
  actions.onForget.mockImplementation(remove);
  actions.onJoin.mockImplementation(remove);
  return {
    ...actions,
    turnTo: (to: number, people = cast) => rerender(panel(people, to)),
  };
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
  expect(names()).toEqual([
    "Mara",
    "Bryn",
    "Not in this chapter",
    "The Keeper",
    "The Mill",
  ]);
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
    "The Mill",
  ]);
  expect(screen.getByText("gone from the harbor")).toBeInTheDocument();
  expect(screen.getByText("Also called The Boy, Tom")).toBeInTheDocument();
  expect(screen.getAllByText(/Also called/)).toHaveLength(1);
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
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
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

describe("corrections", () => {
  const press = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  const field = (name: string) => screen.getByRole("textbox", { name });
  const type = (name: string, value: string) =>
    fireEvent.change(field(name), { target: { value } });
  const answer = (question: string, name: string) =>
    act(async () =>
      fireEvent.click(
        within(screen.getByRole("dialog", { name: question })).getByRole(
          "button",
          { name },
        ),
      ),
    );

  it("sends what has changed about someone", async () => {
    const { onCorrect } = show(3);
    press("Edit Mara");
    expect(field("Name")).toHaveFocus();
    expect(screen.queryByText("A pilot", { selector: "p" })).toBeNull();
    type("Who they are", "A smuggler");
    type("After chapter 2", "back in the harbor");
    await act(async () => press("Save"));
    expect(onCorrect).toHaveBeenCalledWith("characters", "mara", {
      description: "A smuggler",
      status: "back in the harbor",
    });
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByRole("button", { name: "Edit Mara" })).toHaveFocus();
  });

  it("doesn't tell what becomes of someone in the form either", () => {
    show(2);
    press("Edit Mara");
    expect(screen.getAllByRole("textbox")).toHaveLength(3);
    expect(screen.queryByDisplayValue("gone from the harbor")).toBeNull();
  });

  it("saves nothing without a change", () => {
    const { onCorrect } = show(3);
    press("Edit Mara");
    type("Who they are", "A smuggler");
    type("Who they are", "A pilot");
    press("Save");
    expect(onCorrect).not.toHaveBeenCalled();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("asks before it joins two people with one name", async () => {
    const { onCorrect, onJoin } = show(3);
    press("Edit Tomas");
    type("Name", "Anton");
    expect(screen.getByText(/keeps the old name/)).toBeInTheDocument();
    type("Name", " keeper");
    type("Looks", "a boy");
    expect(screen.getByText(/The Keeper already exists/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    // As with Enter in the field for the name
    fireEvent.submit(field("Name").closest("form")!);
    expect(onJoin).not.toHaveBeenCalled();
    await answer("Join Tomas and The Keeper?", "Cancel");
    expect(field("Name")).toHaveValue(" keeper");
    press("Join");
    await answer("Join Tomas and The Keeper?", "Join");
    expect(onCorrect).not.toHaveBeenCalled();
    expect(onJoin.mock.calls).toEqual([
      ["characters", "tomas", "the keeper", { looks: "a boy" }],
    ]);
    expect(screen.getByRole("heading", { name: "People" })).toHaveFocus();
  });

  it("takes names for the same one like the server does", () => {
    const { turnTo } = show(3);
    turnTo(3, [person("Stra\u00dfe"), person("Bryn")]);
    press("Edit Bryn");
    type("Name", "STRASSE");
    expect(screen.getByText(/Stra\u00dfe already exists/)).toBeInTheDocument();
    turnTo(3, [person("Ilgin"), person("Aylin")]);
    press("Edit Aylin");
    type("Name", "Ilg\u0131n");
    expect(screen.queryByText(/already exists/)).toBeNull();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("doesn't join someone with a person who only appears later", () => {
    const { onCorrect } = show(1);
    press("Edit Mara");
    type("Name", "Tomas");
    expect(screen.getByText(/This name is taken/)).toBeInTheDocument();
    expect(screen.queryByText(/Tomas already exists/)).toBeNull();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.submit(field("Name").closest("form")!);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onCorrect).not.toHaveBeenCalled();
  });

  it.each(["the pencil", "Cancel", "another form", "Escape"])(
    "asks before changes are lost with %s",
    async (way) => {
      show(3);
      press("Edit The Mill");
      type("Description", "On the hill");
      press("Draw portrait of Bryn");
      type("Looks", "older");
      const close = () => {
        const looks = field("Looks");
        if (way === "Escape") fireEvent.keyDown(looks, { key: "Escape" });
        else if (way === "Cancel")
          fireEvent.click(within(looks.closest("form")!).getByText("Cancel"));
        else if (way === "the pencil") press("Draw portrait of Bryn");
        else press("Edit Bryn");
      };
      close();
      await answer("Leave without saving?", "Keep editing");
      expect(field("Looks")).toHaveValue("older");
      close();
      await answer("Leave without saving?", "Discard changes");
      expect(screen.queryByDisplayValue("older")).toBeNull();
      // The other form still has changes.
      const left = vi.fn();
      act(() => leave(left));
      expect(left).not.toHaveBeenCalled();
      expect(field("Description")).toHaveValue("On the hill");
    },
  );

  it("shows what was changed on another page in the meantime", () => {
    const { turnTo } = show(3);
    press("Edit Mara");
    type("Who they are", "A smuggler");
    press("Edit the summary of chapter 3");
    type("Summary of chapter 3", "Tomas sails.");
    expect(screen.queryByText(/somewhere else/)).toBeNull();
    const [mara, ...others] = cast;
    turnTo(3, [{ ...mara, description: "A thief", looks: "tall" }, ...others]);
    expect(
      screen.getByText("Changed somewhere else to: A thief"),
    ).toBeInTheDocument();
    expect(field("Who they are")).toHaveValue("A smuggler");
    // Nothing was typed here, so there is nothing to compare.
    expect(field("Looks")).toHaveValue("tall");
    expect(screen.getAllByText(/somewhere else/)).toHaveLength(1);
    turnTo(3, [{ ...mara, description: null }, ...others]);
    expect(screen.getByText("Emptied somewhere else")).toBeInTheDocument();
  });

  it("asks before a form with changes is left", async () => {
    const { turnTo } = show(3);
    const left = vi.fn();
    const question = "Leave without saving?";
    press("Edit The Mill");
    leave(left);
    expect(left).toHaveBeenCalledTimes(1);
    type("Description", "On the hill");
    press("Edit Mara");
    type("Looks", "a tall woman");
    // Mara is in this one, so her card moves.
    turnTo(2);
    act(() => leave(left));
    await answer(question, "Keep editing");
    expect(left).toHaveBeenCalledTimes(1);
    expect(field("Description")).toHaveValue("On the hill");
    expect(field("Looks")).toHaveValue("a tall woman");
    act(() => leave(left));
    await answer(question, "Discard changes");
    expect(left).toHaveBeenCalledTimes(2);
  });

  it("saves once and keeps the focus meanwhile", async () => {
    const { onCorrect } = show(3);
    let finish = (_: boolean) => {};
    onCorrect.mockReturnValue(
      new Promise<boolean>((resolve) => (finish = resolve)),
    );
    press("Edit Mara");
    type("Looks", "a tall woman");
    const save = screen.getByRole("button", { name: "Save" });
    save.focus();
    await act(async () => fireEvent.click(save));
    await act(async () => fireEvent.click(save));
    expect(onCorrect).toHaveBeenCalledTimes(1);
    // What is typed now would not be saved.
    expect(field("Looks")).toHaveAttribute("readonly");
    await act(async () => finish(false));
    expect(field("Looks")).not.toHaveAttribute("readonly");
    expect(save).toHaveFocus();
    expect(field("Looks")).toHaveValue("a tall woman");
  });

  it("keeps the form when it couldn't be saved, and drops it with Escape", async () => {
    const { onCorrect, onClose } = show(3);
    onCorrect.mockResolvedValue(false);
    press("Edit The Mill");
    type("Description", "On the hill");
    await act(async () => press("Save"));
    expect(field("Description")).toHaveValue("On the hill");
    fireEvent.keyDown(field("Description"), { key: "Escape" });
    await answer("Leave without saving?", "Discard changes");
    expect(screen.getByText("By the river")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit The Mill" })).toHaveFocus();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("asks before it deletes someone", async () => {
    const { onForget } = show(3);
    press("Edit Mara");
    press("Delete Mara");
    expect(
      screen.getByRole("dialog", { name: "Delete Mara?" }),
    ).toHaveTextContent("Their portrait is deleted too.");
    expect(onForget).not.toHaveBeenCalled();
    await answer("Delete Mara?", "Delete");
    expect(onForget).toHaveBeenCalledWith("characters", "mara");
    expect(screen.getByRole("heading", { name: "People" })).toHaveFocus();
  });

  it("changes the summary of the chapter", async () => {
    const { onSummary } = show(3);
    press("Edit the summary of chapter 3");
    type("Summary of chapter 3", "Tomas sails.");
    await act(async () => press("Save"));
    expect(onSummary).toHaveBeenCalledWith(3, "Tomas sails.");
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("opens one form of a person at a time", () => {
    show(2);
    press("Draw portrait of Bryn");
    press("Edit Bryn");
    expect(screen.getAllByRole("textbox")).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Draw" })).toBeNull();
  });
});
