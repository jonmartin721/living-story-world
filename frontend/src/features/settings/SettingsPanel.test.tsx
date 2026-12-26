import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SettingsPanel } from "./SettingsPanel";
import { api } from "../../api/client";
import type { SettingsResponse } from "../../api/types";

vi.mock("../../api/client", () => ({
  api: {
    getProviders: vi.fn(),
    checkLocalModels: vi.fn(),
    getLocalServers: vi.fn(),
  },
}));
const settings: SettingsResponse = {
  text_provider: "gemini",
  image_provider: "none",
  default_text_model: "saved-model",
  default_image_model: "",
  default_style_pack: "storybook-ink",
  default_preset: "cozy-adventure",
  reader_font_family: "Georgia",
  reader_font_size: "medium",
  has_openai_key: false,
  has_openrouter_key: false,
  has_gemini_key: true,
};
beforeEach(() => {
  vi.mocked(api.getLocalServers).mockResolvedValue({ text: [], comfyui: [] });
  vi.mocked(api.getProviders).mockResolvedValue({
    text: {
      gemini: {
        name: "Google Gemini",
        url: "",
        models: [
          {
            id: "gemini-current",
            name: "Current Gemini",
            note: "",
            input_price: 0.3,
            output_price: 2.5,
          },
        ],
      },
      local: {
        name: "Local server",
        url: "",
        models: [
          {
            id: "",
            name: "Local server model",
            note: "Local",
            input_price: 0,
            output_price: 0,
          },
        ],
      },
      ollama: {
        name: "Ollama",
        url: "",
        models: [
          {
            id: "",
            name: "First installed model",
            note: "Local",
            input_price: 0,
            output_price: 0,
          },
        ],
      },
    },
    image: {
      comfyui: {
        name: "ComfyUI",
        url: "",
        models: [
          {
            id: "workflow",
            name: "ComfyUI model",
            note: "Local",
            input_price: 0,
            output_price: 0,
          },
        ],
      },
      none: {
        name: "No illustrations",
        url: "",
        models: [
          {
            id: "",
            name: "Text only",
            note: "No cost",
            input_price: null,
            output_price: null,
          },
        ],
      },
    },
    reviewed_on: "2026-09-21",
  });
});

it("preserves a saved model and only submits changed fields", async () => {
  const onSave = vi.fn();
  render(
    <SettingsPanel
      settings={settings}
      busy={false}
      onSave={onSave}
      onClearKeys={vi.fn()}
    />,
  );
  await screen.findByRole("combobox", { name: "Writing provider" });
  expect(screen.getByRole("textbox", { name: /Model ID/ })).toHaveValue(
    "saved-model",
  );
  fireEvent.change(screen.getByRole("combobox", { name: "Writing provider" }), {
    target: { value: "ollama" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      text_provider: "ollama",
      default_text_model: "",
    }),
  );
});

it("keeps an unsuccessful draft and offers a guarded exit", async () => {
  const onClose = vi.fn();
  render(
    <SettingsPanel
      settings={settings}
      busy={false}
      onSave={vi.fn().mockRejectedValue(new Error("Offline"))}
      onClearKeys={vi.fn()}
      onClose={onClose}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "New worlds" }));
  fireEvent.change(screen.getByLabelText("Default story tone"), {
    target: { value: "noir-mystery" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
  expect(screen.getByLabelText("Default story tone")).toHaveValue(
    "noir-mystery",
  );
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onClose).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
  expect(onClose).toHaveBeenCalledOnce();
});

it("requires confirmation before clearing connections", async () => {
  const clear = vi.fn();
  render(
    <SettingsPanel
      settings={settings}
      busy={false}
      onSave={vi.fn()}
      onClearKeys={clear}
    />,
  );
  await screen.findByRole("combobox", { name: "Writing provider" });
  fireEvent.click(screen.getByRole("button", { name: "Connections" }));
  fireEvent.click(screen.getByRole("button", { name: /Clear all API keys/ }));
  expect(clear).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep keys" }));
  expect(clear).not.toHaveBeenCalled();
});

const llamaCpp = {
  provider: "local",
  name: "llama.cpp",
  base_url: "http://127.0.0.1:8080/v1",
  models: [
    {
      id: "story-model",
      context_tokens: 4096,
      automatic_tokens: 4096,
      loaded: true,
    },
  ],
};

function open(changes: Partial<SettingsResponse> = {}) {
  const onSave = vi.fn();
  render(
    <SettingsPanel
      settings={{ ...settings, ...changes }}
      busy={false}
      onSave={onSave}
      onClearKeys={vi.fn()}
    />,
  );
  return onSave;
}

it("switches to a running server and warns about its small context", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [llamaCpp],
    comfyui: [],
  });
  const onSave = open({
    local_base_url: "http://127.0.0.1:1234/v1",
    local_context_tokens: 65536,
  });
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Use llama.cpp at 127.0.0.1:8080",
    }),
  );
  expect(screen.getByText("In use")).toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "Writing model" })).toHaveValue(
    "story-model",
  );
  expect(
    screen.getByRole("option", { name: "Automatic · 4,096 tokens" }),
  ).toBeInTheDocument();
  expect(screen.getByText(/forgets earlier parts/)).toHaveTextContent(
    "llama.cpp gives this model only 4,096 tokens",
  );
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      text_provider: "local",
      local_base_url: "http://127.0.0.1:8080/v1",
      default_text_model: "story-model",
      local_context_tokens: 0,
    }),
  );
});

it("only mentions missing servers to someone who writes with one", async () => {
  open();
  await screen.findByRole("combobox", { name: "Writing provider" });
  expect(screen.queryByText("Running now")).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("combobox", { name: "Writing provider" }), {
    target: { value: "local" },
  });
  expect(
    await screen.findByText(/No model server answered/),
  ).toBeInTheDocument();
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [llamaCpp],
    comfyui: [],
  });
  fireEvent.click(screen.getByRole("button", { name: "Look again" }));
  expect(
    await screen.findByRole("button", { name: /Use llama.cpp/ }),
  ).toBeInTheDocument();
});

it("shows what a typed address answered until the address changes", async () => {
  vi.mocked(api.checkLocalModels).mockResolvedValue(llamaCpp);
  open({ text_provider: "local", local_base_url: "http://127.0.0.1:1234/v1" });
  const address = await screen.findByRole("textbox", {
    name: /Server address/,
  });
  fireEvent.change(address, { target: { value: "http://127.0.0.1:8080" } });
  fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
  expect(
    await screen.findByText("Connected to llama.cpp · 1 model available"),
  ).toBeInTheDocument();
  expect(address).toHaveValue("http://127.0.0.1:8080/v1");
  expect(
    screen.getByRole("option", { name: "story-model" }),
  ).toBeInTheDocument();
  fireEvent.change(address, { target: { value: "http://127.0.0.1:9000/v1" } });
  expect(screen.queryByText(/Connected to/)).not.toBeInTheDocument();
  expect(
    screen.queryByRole("option", { name: "story-model" }),
  ).not.toBeInTheDocument();
});

it("offers a running ComfyUI for illustrations", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [],
    comfyui: ["http://127.0.0.1:8188"],
  });
  const onSave = open({ comfyui_base_url: "http://127.0.0.1:8188" });
  fireEvent.click(
    await screen.findByRole("button", { name: "Use ComfyUI at 127.0.0.1:8188" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      image_provider: "comfyui",
      default_image_model: "workflow",
    }),
  );
});
