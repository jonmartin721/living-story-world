import { act, fireEvent, render, screen } from "@testing-library/react";
import { api } from "../../api/client";
import type { WorldDetail } from "../../api/types";
import { detail, settings } from "../../testing/samples";
import { styles, styleSample } from "./options";
import { WorldEditor } from "./WorldEditor";

vi.mock("../../api/client");

const show = (world?: WorldDetail, changes: Partial<typeof settings> = {}) => {
  const onSubmit = vi.fn().mockResolvedValue(undefined);
  const onClose = vi.fn();
  render(
    <WorldEditor
      world={world}
      settings={{ ...settings, ...changes }}
      onSubmit={onSubmit}
      onClose={onClose}
    />,
  );
  return { onSubmit, onClose };
};
const title = () => screen.getByRole("textbox", { name: "Title" });
const premise = () => screen.getByRole("textbox", { name: "Premise" });
const type = (field: HTMLElement, value: string) =>
  fireEvent.change(field, { target: { value } });
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));

beforeEach(() => vi.resetAllMocks());

it("starts from the choices in Settings", async () => {
  const { onSubmit } = show(undefined, {
    default_style_pack: "gouache",
    default_preset: "gothic-horror",
  });
  type(title(), " The Ferry ");
  type(premise(), "A ferry with a greenhouse.");
  fireEvent.click(screen.getByRole("switch"));
  await act(async () => press("Write the first chapter"));
  expect(onSubmit).toHaveBeenCalledWith(
    expect.objectContaining({
      title: "The Ferry",
      style_pack: "gouache",
      preset: "gothic-horror",
      enable_choices: false,
    }),
    true,
  );
});

it("has a picture for each art style", () => {
  expect(styles.filter((style) => !styleSample(style))).toEqual([]);
});

it("needs a title and a premise", () => {
  show();
  type(title(), "   ");
  type(premise(), "A ferry");
  expect(
    screen.getByRole("button", { name: "Write the first chapter" }),
  ).toBeDisabled();
  expect(screen.getByRole("button", { name: "Only create" })).toBeDisabled();
});

it("keeps the form when it can't be saved", async () => {
  const { onSubmit } = show();
  onSubmit.mockRejectedValue(new Error("That title is taken."));
  type(title(), "The Ferry");
  type(premise(), "A ferry");
  await act(async () => press("Only create"));
  expect(screen.getByRole("alert")).toHaveTextContent("That title is taken.");
  expect(title()).toHaveValue("The Ferry");
  expect(title()).toBeEnabled();
});

it("can take back an idea", async () => {
  vi.mocked(api.getRandomWorld).mockResolvedValue({
    title: "Harbor",
    theme: "A flooded city",
    style_pack: "noir-sketch",
    preset: "noir-mystery",
    memory: "The gates are locked.",
    is_sample: true,
  });
  show();
  type(title(), "My own title");
  fireEvent.click(screen.getByRole("radio", { name: "Teen" }));
  await act(async () => press("Random idea"));
  expect(title()).toHaveValue("Harbor");
  expect(api.getRandomWorld).toHaveBeenCalledWith("teen");
  expect(screen.getByRole("radio", { name: "Teen" })).toBeChecked();
  expect(screen.getByRole("status")).toHaveTextContent("built-in example");
  press("Undo");
  expect(title()).toHaveValue("My own title");
  expect(screen.queryByRole("status")).toBeNull();
});

it("keeps what is typed while the model thinks", async () => {
  let answer = (_: Awaited<ReturnType<typeof api.getRandomWorld>>) => {};
  vi.mocked(api.getRandomWorld).mockReturnValue(
    new Promise((resolve) => (answer = resolve)),
  );
  show();
  type(title(), "Before");
  press("Random idea");
  type(title(), "Typed while thinking");
  await act(async () =>
    answer({
      title: "Harbor",
      theme: "A flooded city",
      style_pack: "noir-sketch",
      preset: "noir-mystery",
      memory: "",
    }),
  );
  expect(title()).toHaveValue("Typed while thinking");
  expect(premise()).toHaveValue("A flooded city");
  press("Undo");
  expect(title()).toHaveValue("Typed while thinking");
  expect(premise()).toHaveValue("");
});

it("asks before it drops changes", () => {
  const { onClose } = show(detail("Harbor"));
  type(premise(), "A town under glass");
  press("Back");
  press("Keep editing");
  expect(onClose).not.toHaveBeenCalled();
  expect(premise()).toHaveValue("A town under glass");
  press("Back");
  press("Discard changes");
  expect(onClose).toHaveBeenCalledOnce();
});

it("leaves an unchanged form without asking", () => {
  const { onClose } = show(detail("Harbor"));
  press("Back");
  expect(onClose).toHaveBeenCalledOnce();
});

it.each([
  ["ollama", ["gemini"], 1],
  ["gemini", ["gemini"], 0],
  // Nothing in the app offers this model any more.
  ["gemini", [], 1],
])(
  "says when a saved model isn't used (%s with a model of %o)",
  (provider, providers, notes) => {
    const world = detail("Harbor");
    world.config = {
      ...world.config,
      text_model: "gemini-flash",
      text_model_providers: providers,
    };
    show(world, { text_provider: provider });
    expect(screen.queryAllByText(/belongs to another service/)).toHaveLength(
      notes,
    );
  },
);
