import { fireEvent, render, screen } from "@testing-library/react";
import type { WorldDetail } from "../../api/types";
import { WorldEditor } from "./WorldEditor";

it("submits the generated world and preserves edited memory", () => {
  const onSubmit = vi.fn();
  render(
    <WorldEditor
      mode="create"
      world={null}
      busy={false}
      onCancel={vi.fn()}
      onSubmit={onSubmit}
      randomWorld={{
        title: "Harbor",
        theme: "A flooded city",
        style_pack: "noir-sketch",
        preset: "noir-mystery",
        maturity_level: "teen",
        memory: "The gates are locked.",
      }}
    />,
  );
  fireEvent.change(screen.getByLabelText("Memory and lore"), {
    target: { value: "The gates open only at dawn." },
  });
  fireEvent.click(screen.getByLabelText("Branching choices"));
  fireEvent.click(screen.getByRole("button", { name: "Create world" }));
  expect(onSubmit).toHaveBeenCalledWith(
    expect.objectContaining({
      title: "Harbor",
      theme: "A flooded city",
      style_pack: "noir-sketch",
      memory: "The gates open only at dawn.",
      enable_choices: false,
    }),
  );
});

it("does not submit a whitespace-only title", () => {
  render(
    <WorldEditor
      mode="create"
      world={null}
      randomWorld={null}
      busy={false}
      onCancel={vi.fn()}
      onSubmit={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText("World title"), {
    target: { value: "   " },
  });
  fireEvent.change(screen.getByLabelText("Premise"), {
    target: { value: "A story" },
  });
  expect(screen.getByRole("button", { name: "Create world" })).toBeDisabled();
});

it("uses saved creation defaults without overwriting a form in progress", () => {
  const props = {
    mode: "create" as const,
    world: null,
    randomWorld: null,
    busy: false,
    onCancel: vi.fn(),
    onSubmit: vi.fn(),
  };
  const { rerender } = render(
    <WorldEditor
      {...props}
      settings={{
        default_style_pack: "noir-sketch",
        default_preset: "noir-mystery",
      }}
    />,
  );
  expect(screen.getByLabelText("Art style")).toHaveValue("noir-sketch");
  expect(screen.getByLabelText("Story tone")).toHaveValue("noir-mystery");
  fireEvent.change(screen.getByLabelText("World title"), {
    target: { value: "My story" },
  });
  rerender(
    <WorldEditor
      {...props}
      settings={{
        default_style_pack: "storybook-ink",
        default_preset: "cozy-adventure",
      }}
    />,
  );
  expect(screen.getByLabelText("World title")).toHaveValue("My story");
  expect(screen.getByLabelText("Art style")).toHaveValue("noir-sketch");
});

it("says when a saved model belongs to another provider", () => {
  const world = {
    config: {
      title: "Harbor",
      theme: "A flooded city",
      style_pack: "storybook-ink",
      preset: "cozy-adventure",
      maturity_level: "general",
      slug: "harbor",
      text_model: "gemini-2.5-flash",
      image_model: "",
      text_model_providers: ["gemini"],
      image_model_providers: [],
    },
  } as unknown as WorldDetail;
  const editor = (provider: string) => (
    <WorldEditor
      mode="edit"
      world={world}
      randomWorld={null}
      busy={false}
      onCancel={vi.fn()}
      onSubmit={vi.fn()}
      settings={{
        default_style_pack: "storybook-ink",
        default_preset: "cozy-adventure",
        text_provider: provider,
        image_provider: "none",
      }}
    />
  );
  const { rerender } = render(editor("ollama"));
  expect(screen.getAllByText(/belongs to another provider/)).toHaveLength(1);
  rerender(editor("gemini"));
  expect(screen.queryByText(/belongs to another provider/)).toBeNull();
  // Nothing in the app offers this one any more.
  world.config.text_model_providers = [];
  rerender(editor("gemini"));
  expect(screen.getAllByText(/belongs to another provider/)).toHaveLength(1);
});

it("keeps a half-filled form when the open world changes in the background", () => {
  const props = {
    mode: "create" as const,
    world: { config: { slug: "harbor" } } as WorldDetail,
    randomWorld: null,
    busy: false,
    onCancel: vi.fn(),
    onSubmit: vi.fn(),
  };
  const { rerender } = render(<WorldEditor {...props} />);
  fireEvent.change(screen.getByLabelText("Premise"), {
    target: { value: "A town under glass" },
  });
  rerender(<WorldEditor {...props} world={{ ...props.world }} />);
  expect(screen.getByLabelText("Premise")).toHaveValue("A town under glass");
});
