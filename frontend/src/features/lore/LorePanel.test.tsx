import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { WorldDetail } from "../../api/types";
import { LorePanel } from "./LorePanel";

const world = {
  config: { slug: "harbor", theme: "A flooded city" },
  state: {
    characters: {
      bryn: {
        id: "bryn",
        name: "Bryn",
        looks: "a tall person",
        portrait: "bryn-1.png",
        status: "On the pier.",
      },
      olin: { id: "olin", name: "Olin" },
    },
    locations: {},
  },
  chapters: [],
} as unknown as WorldDetail;

it("shows a portrait for everyone who has one", () => {
  render(<LorePanel world={world} />);
  expect(screen.getByRole("img", { name: "Portrait of Bryn" })).toHaveAttribute(
    "src",
    "/worlds/harbor/media/portraits/bryn-1.png",
  );
  expect(screen.getAllByRole("img")).toHaveLength(1);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it("draws a portrait again from edited looks", async () => {
  const onDraw = vi.fn().mockResolvedValue(undefined);
  render(<LorePanel world={world} onDraw={onDraw} />);
  fireEvent.click(
    screen.getByRole("button", { name: "Change portrait of Bryn" }),
  );
  const looks = screen.getByLabelText("Looks");
  expect(looks).toHaveValue("a tall person");
  fireEvent.change(looks, { target: { value: "a short person" } });
  fireEvent.click(screen.getByRole("button", { name: "Draw portrait" }));
  await waitFor(() => expect(looks).not.toBeInTheDocument());
  expect(onDraw).toHaveBeenCalledWith("bryn", "a short person");
});

it("keeps the edited looks when drawing fails", async () => {
  const onDraw = vi.fn().mockRejectedValue(new Error("Start ComfyUI"));
  render(<LorePanel world={world} onDraw={onDraw} />);
  fireEvent.click(
    screen.getByRole("button", { name: "Draw portrait of Olin" }),
  );
  fireEvent.change(screen.getByLabelText("Looks"), {
    target: { value: "a sailor" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Draw portrait" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Start ComfyUI");
  expect(screen.getByLabelText("Looks")).toHaveValue("a sailor");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByLabelText("Looks")).not.toBeInTheDocument();
});
