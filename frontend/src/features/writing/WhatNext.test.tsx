import { fireEvent, render, screen } from "@testing-library/react";
import { chapter } from "../../testing/samples";
import { WhatNext, type Next } from "./WhatNext";

const choices = [
  { id: "stay", text: "Stay", description: "The tide is coming in" },
  { id: "run", text: "Run" },
];
const show = (offered = choices, queued?: Next) => {
  const onNext = vi.fn();
  const view = render(
    <WhatNext
      slug="harbor"
      chapter={chapter(2, { choices: offered })}
      queued={queued}
      options={{ no_images: false, chapter_length: "medium" }}
      canDraw
      onOptions={vi.fn()}
      onNext={onNext}
    />,
  );
  return { ...view, onNext };
};
const field = () => screen.getByRole("textbox");

beforeEach(() => sessionStorage.clear());

it("picks a choice with its number", () => {
  const { onNext } = show();
  fireEvent.keyDown(document.body, { key: "2" });
  expect(onNext).toHaveBeenCalledWith({ choice_id: "run" });
  fireEvent.keyDown(document.body, { key: "3" });
  fireEvent.keyDown(field(), { key: "1" });
  fireEvent.keyDown(document.body, { key: "1", ctrlKey: true });
  expect(onNext).toHaveBeenCalledTimes(1);
});

it("doesn't pick a choice that is out of view", () => {
  const { onNext } = show();
  vi.spyOn(
    screen.getByRole("region", { name: "What happens next" }),
    "getBoundingClientRect",
  ).mockReturnValue(new DOMRect(0, window.innerHeight + 10, 600, 300));
  fireEvent.keyDown(document.body, { key: "1" });
  expect(onNext).not.toHaveBeenCalled();
});

it("sends the reader's words with Enter, but not with Shift and Enter", () => {
  const { onNext } = show();
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onNext).not.toHaveBeenCalled();
  fireEvent.change(field(), { target: { value: "She waits." } });
  fireEvent.keyDown(field(), { key: "Enter", shiftKey: true });
  expect(onNext).not.toHaveBeenCalled();
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onNext).toHaveBeenCalledWith({ own_choice: "She waits." });
});

it("keeps the words until the chapter is left behind", () => {
  const { unmount } = show();
  fireEvent.change(field(), { target: { value: "She waits." } });
  unmount();
  show();
  expect(field()).toHaveValue("She waits.");
});

it("goes on without a choice when there are none", () => {
  const { onNext } = show([]);
  fireEvent.click(screen.getByRole("button", { name: "Write the next chapter" }));
  expect(onNext).toHaveBeenCalledWith({});
});

it("takes nothing more while the next chapter is waiting", () => {
  const { onNext } = show(choices, { choice_id: "run" });
  expect(screen.getByRole("button", { name: /^Run/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: /^Stay/ })).toBeDisabled();
  fireEvent.keyDown(document.body, { key: "1" });
  fireEvent.change(field(), { target: { value: "She waits." } });
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(onNext).not.toHaveBeenCalled();
});
