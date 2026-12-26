import { fireEvent, render, screen } from "@testing-library/react";
import type { WorldDetail } from "../../api/types";
import { ExportDialog } from "./ExportDialog";

const world = {
  config: { title: "Harbor", slug: "harbor" },
  state: { characters: { mara: { id: "mara", name: "Mara" } } },
  chapters: [
    { number: 1, title: "Low Tide", scene: "/one.png" },
    { number: 2, title: "The Bell", scene: "/two.png" },
    { number: 3, title: "Fog", scene: null },
  ],
} as unknown as WorldDetail;

const query = (element: HTMLElement, attribute: string) => {
  const address = new URL(element.getAttribute(attribute)!, "http://app");
  return [address.pathname, Object.fromEntries(address.searchParams)];
};

it("downloads the book with the chosen options", () => {
  render(<ExportDialog world={world} onClose={vi.fn()} />);
  const download = screen.getByRole("link", { name: "Download" });
  expect(download).toHaveAttribute("download");
  expect(query(download, "href")).toEqual([
    "/api/worlds/harbor/export/epub",
    { characters: "true" },
  ]);
  expect(screen.getByLabelText("Cover picture")).toHaveValue("2");
  expect(screen.queryByRole("option", { name: "Fog" })).toBeNull();

  fireEvent.click(screen.getByRole("radio", { name: /Web page/ }));
  fireEvent.click(screen.getByLabelText("Add the characters at the end"));
  fireEvent.change(screen.getByLabelText("Cover picture"), {
    target: { value: "1" },
  });
  expect(query(download, "href")).toEqual([
    "/api/worlds/harbor/export/html",
    { characters: "false", cover_chapter: "1" },
  ]);
  expect(
    query(screen.getByRole("img", { name: "Cover of Harbor" }), "src"),
  ).toEqual(["/api/worlds/harbor/export/cover", { cover_chapter: "1" }]);
});

it("leaves out choices a world has no use for", () => {
  render(
    <ExportDialog
      world={{
        ...world,
        chapters: world.chapters.slice(1),
        state: { ...world.state, characters: {} },
      }}
      onClose={vi.fn()}
    />,
  );
  expect(screen.queryByLabelText("Cover picture")).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
});
