import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { SettingsPanel } from "./SettingsPanel";
import { api } from "../../api/client";
import type { SettingsResponse } from "../../api/types";

vi.mock("../../api/client", () => ({
  api: {
    getProviders: vi.fn(),
    checkLocalModels: vi.fn(),
    getLocalServers: vi.fn(),
    checkSpeech: vi.fn(),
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
  speech_base_url: "http://127.0.0.1:8880/v1",
  speech_voice: "",
  has_openai_key: false,
  has_openrouter_key: false,
  has_gemini_key: true,
};
beforeEach(() => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [],
    comfyui: [],
    speech: [],
  });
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
    speech: [],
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
    speech: [],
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
    speech: [],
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

const remote = {
  provider: "local",
  name: "vLLM",
  base_url: "http://192.168.1.20:8000/v1",
  models: [
    { ...llamaCpp.models[0], id: "big-model" },
    { ...llamaCpp.models[0], id: "small-model" },
  ],
};
const onLlamaCpp = {
  text_provider: "local",
  local_base_url: llamaCpp.base_url,
  default_text_model: "story-model",
};
const addressField = () =>
  screen.findByRole("textbox", { name: /Server address/ });

it("keeps a checked server on another computer after looking again", async () => {
  vi.mocked(api.checkLocalModels).mockResolvedValue(remote);
  open({ ...onLlamaCpp, local_base_url: "http://127.0.0.1:1234/v1" });
  fireEvent.change(await addressField(), {
    target: { value: remote.base_url },
  });
  fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
  await screen.findByText(/Connected to vLLM/);
  fireEvent.change(screen.getByRole("combobox", { name: "Writing model" }), {
    target: { value: "small-model" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Look again" }));
  await screen.findByRole("button", { name: "Look again" });
  expect(screen.getByText("In use")).toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "Writing model" })).toHaveValue(
    "small-model",
  );
});

it("stops listing a server that no longer answers", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [llamaCpp],
    comfyui: [],
    speech: [],
  });
  vi.mocked(api.checkLocalModels).mockRejectedValue(new Error("Not answering"));
  open(onLlamaCpp);
  expect(await screen.findByText("In use")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
  expect(await screen.findByText("Not answering")).toBeInTheDocument();
  expect(screen.queryByText("In use")).not.toBeInTheDocument();
});

it("ignores a check that finishes after moving to another section", async () => {
  let answer = (_: typeof remote) => {};
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [llamaCpp],
    comfyui: [],
    speech: [],
  });
  vi.mocked(api.checkLocalModels).mockReturnValue(
    new Promise((resolve) => (answer = resolve)),
  );
  open({ ...onLlamaCpp, local_base_url: "http://192.168.1.20:8000" });
  await addressField();
  fireEvent.click(screen.getByRole("button", { name: "Check connection" }));
  fireEvent.click(screen.getByRole("button", { name: "Connections" }));
  fireEvent.click(screen.getByRole("button", { name: "Story generation" }));
  fireEvent.click(await screen.findByRole("button", { name: /Use llama.cpp/ }));
  await act(async () => answer(remote));
  expect(await addressField()).toHaveValue(llamaCpp.base_url);
});

it("warns about the only model of a server even when another name is saved", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [llamaCpp],
    comfyui: [],
    speech: [],
  });
  open({ ...onLlamaCpp, default_text_model: "last-weeks-model" });
  expect(await screen.findByText(/forgets earlier parts/)).toBeInTheDocument();
});

it("sends the model along with a new provider even when its name stays the same", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [{ ...llamaCpp, provider: "ollama", name: "Ollama" }],
    comfyui: [],
    speech: [],
  });
  const onSave = open({ ...onLlamaCpp, ollama_base_url: llamaCpp.base_url });
  fireEvent.click(await screen.findByRole("button", { name: /Use Ollama/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      text_provider: "ollama",
      default_text_model: "story-model",
    }),
  );
});

const kokoro = {
  name: "Kokoro",
  base_url: "http://127.0.0.1:8880/v1",
  voices: [
    { id: "af_heart", name: "Heart", group: "American women" },
    { id: "bm_george", name: "George", group: "British men" },
  ],
};

it("offers the voices of a running speech server", async () => {
  vi.mocked(api.getLocalServers).mockResolvedValue({
    text: [],
    comfyui: [],
    speech: [kokoro],
  });
  const onSave = open({ speech_base_url: kokoro.base_url });
  const voice = await screen.findByRole("combobox", { name: "Voice" });
  expect(voice).toHaveValue("af_heart");
  expect(
    screen.queryByRole("link", { name: "How to get Kokoro" }),
  ).not.toBeInTheDocument();
  fireEvent.change(voice, { target: { value: "bm_george" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({ speech_voice: "bm_george" }),
  );
});

it("checks a speech server on another computer", async () => {
  vi.mocked(api.checkSpeech).mockRejectedValueOnce(new Error("Not answering"));
  const onSave = open({
    speech_base_url: kokoro.base_url,
    speech_voice: "bm_george",
  });
  expect(
    await screen.findByRole("link", { name: "How to get Kokoro" }),
  ).toBeInTheDocument();
  const address = screen.getByRole("textbox", {
    name: "Speech server address",
  });
  const check = screen.getByRole("button", { name: "Check speech connection" });
  fireEvent.change(address, { target: { value: "192.168.1.20:8880" } });
  fireEvent.click(check);
  expect(await screen.findByText("Not answering")).toBeInTheDocument();
  expect(
    screen.queryByRole("combobox", { name: "Voice" }),
  ).not.toBeInTheDocument();

  const other = {
    name: "Speech server",
    base_url: "http://192.168.1.20:8880/v1",
    voices: [{ id: "alloy", name: "alloy", group: "" }],
  };
  vi.mocked(api.checkSpeech).mockResolvedValueOnce(other);
  fireEvent.click(check);
  expect(
    await screen.findByRole("combobox", { name: "Voice" }),
  ).toBeInTheDocument();
  expect(address).toHaveValue(other.base_url);
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      speech_base_url: other.base_url,
      speech_voice: "",
    }),
  );
});
