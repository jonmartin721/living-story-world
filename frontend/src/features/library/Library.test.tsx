import { fireEvent, render, screen, within } from "@testing-library/react";
import type { WorldSummary } from "../../api/types";
import { summary } from "../../testing/samples";
import { Library } from "./Library";

const show = (worlds: WorldSummary[], writing?: string) => {
  const actions = { onSearch: vi.fn(), onExport: vi.fn(), onDelete: vi.fn() };
  render(
    <Library
      worlds={worlds}
      damaged={[
        {
          title: "Old",
          folder: "/worlds/old",
          problem: "Its world.json is damaged.",
        },
      ]}
      writing={writing}
      colors="pictures"
      {...actions}
    />,
  );
  return actions;
};
const tile = (name: string) =>
  within(screen.getByRole("heading", { name }).closest("article")!);

it("says where the world read last goes on", () => {
  show([
    summary("Harbor", { resume: { chapter: 2, title: "Fog", minutes: 3 } }),
  ]);
  expect(screen.getByText("Fog, 3 min left")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Continue" })).toHaveAttribute(
    "href",
    "#/worlds/Harbor",
  );
});

it("lists the worlds that can't be opened", () => {
  show([summary("Harbor")]);
  const list = screen.getByRole("region", { name: "Can't be opened" });
  expect(within(list).getByRole("listitem")).toHaveTextContent(
    "OldIts world.json is damaged./worlds/old",
  );
});

it("asks for a decision at the end of the latest chapter", () => {
  show([
    summary("Harbor", { resume: { chapter: 2, title: "Fog", minutes: 0 } }),
  ]);
  expect(
    screen.getByText("Fog, choose what happens next"),
  ).toBeInTheDocument();
});

it("shows what is new in the other worlds", () => {
  show(
    [
      summary("Harbor"),
      summary("Forest", { new_chapter: true, last_read: "2026-01-05" }),
      summary("Mill", { chapter_count: 0 }),
      summary("Coast", { chapter_count: 1 }),
      summary("Ferry", { new_chapter: true }),
    ],
    "Ferry",
  );
  expect(tile("Forest").getByText("New chapter")).toBeInTheDocument();
  expect(tile("Mill").getByText("No chapters yet")).toBeInTheDocument();
  expect(tile("Coast").getByText("1 chapter")).toBeInTheDocument();
  expect(tile("Ferry").getByText("Being written")).toBeInTheDocument();
});

it("holds back what a world can't do yet", () => {
  const { onExport } = show(
    [summary("Harbor"), summary("Mill", { chapter_count: 0 })],
    "Mill",
  );
  fireEvent.click(screen.getByRole("button", { name: "More for Mill" }));
  expect(screen.getByRole("button", { name: "Export" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Delete world" })).toBeDisabled();
  fireEvent.keyDown(screen.getByRole("button", { name: "Export" }), {
    key: "Escape",
  });
  expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
  expect(screen.getByRole("button", { name: "More for Mill" })).toHaveFocus();

  fireEvent.click(screen.getByRole("button", { name: "More for Harbor" }));
  fireEvent.click(screen.getByRole("button", { name: "Export" }));
  expect(onExport).toHaveBeenCalledWith(
    expect.objectContaining({ slug: "Harbor" }),
  );
});
