import { act, fireEvent, render, screen } from "@testing-library/react";
import { api } from "../../api/client";
import type {
  LocalServer,
  LocalServers,
  SettingsResponse,
} from "../../api/types";
import { colors, settings } from "../../testing/samples";
import { useFirstServer } from "../settings/useFirstServer";
import { FirstRun } from "./FirstRun";

vi.mock("../../api/client");

const llamaCpp: LocalServer = {
  provider: "local",
  name: "llama.cpp",
  base_url: "http://127.0.0.1:8080/v1",
  models: [
    {
      id: "story-model",
      context_tokens: 32768,
      automatic_tokens: 32768,
      loaded: true,
    },
  ],
};
const ollama = {
  ...llamaCpp,
  provider: "ollama",
  name: "Ollama",
  base_url: settings.ollama_base_url!,
};
const running = (...text: LocalServer[]) =>
  vi
    .mocked(api.getLocalServers)
    .mockResolvedValue({ text, comfyui: [], speech: [] });
function Start({
  settings,
  onSettings,
}: {
  settings: SettingsResponse;
  onSettings: () => void;
}) {
  const { servers, looking, look, use } = useFirstServer({
    settings,
    shown: true,
    onChange: onSettings,
    onFound: vi.fn(),
  });
  return (
    <FirstRun
      settings={settings}
      sample={{ picture: "/api/sample/picture", colors }}
      damaged={[]}
      servers={servers}
      looking={looking}
      onRead={vi.fn()}
      onUse={use}
      onLook={look}
    />
  );
}
const page = (
  onSettings: () => void,
  changes: Partial<SettingsResponse> = {},
) => <Start settings={{ ...settings, ...changes }} onSettings={onSettings} />;
const show = (changes: Partial<SettingsResponse> = {}) => {
  const onSettings = vi.fn();
  render(page(onSettings, changes));
  return onSettings;
};

beforeEach(() => localStorage.clear());

it("takes the server that answers when the one in use doesn't", async () => {
  running({ ...llamaCpp, name: "Empty", models: [] }, llamaCpp);
  const onSettings = show();
  await screen.findByText("llama.cpp");
  expect(onSettings).toHaveBeenCalledExactlyOnceWith({
    text_provider: "local",
    local_base_url: "http://127.0.0.1:8080/v1",
    default_text_model: "story-model",
    local_context_tokens: 0,
  });
});

it("changes nothing when the one in use answers", async () => {
  running(llamaCpp, ollama);
  const onSettings = show();
  expect(await screen.findByText("In use")).toBeInTheDocument();
  expect(onSettings).not.toHaveBeenCalled();
});

it("doesn't call a server without models ready", async () => {
  running({ ...ollama, models: [] }, { ...llamaCpp, models: [] });
  const onSettings = show();
  expect(
    await screen.findByText("Download a model in Ollama, then look again."),
  ).toBeInTheDocument();
  expect(screen.getAllByText(/no models/)).toHaveLength(2);
  expect(screen.queryByText("In use")).toBeNull();
  expect(screen.queryByRole("button", { name: /Use/ })).toBeNull();
  expect(
    screen.getByRole("link", { name: "How to set up a model" }),
  ).toBeInTheDocument();
  expect(onSettings).not.toHaveBeenCalled();
});

it("prefers a server with a loaded model to one without", async () => {
  const [model] = llamaCpp.models;
  running(
    { ...ollama, models: [] },
    { ...llamaCpp, name: "Idle", models: [{ ...model, loaded: false }] },
    {
      ...llamaCpp,
      name: "LM Studio",
      base_url: "http://127.0.0.1:1234/v1",
      models: [{ ...model, id: "other", loaded: false }, model],
    },
  );
  const onSettings = show();
  await screen.findByText("LM Studio");
  expect(onSettings).toHaveBeenCalledExactlyOnceWith({
    text_provider: "local",
    local_base_url: "http://127.0.0.1:1234/v1",
    default_text_model: "story-model",
    local_context_tokens: 0,
  });
});

it.each([
  ["a hosted service", { text_provider: "gemini" }],
  ["a model", { default_text_model: "gemma4" }],
  ["another computer", { ollama_base_url: "http://192.168.1.20:11434/v1" }],
  ["another port", { ollama_base_url: "http://127.0.0.1:8053/v1" }],
  ["a context size", { local_context_tokens: 4096 }],
])("keeps %s that was chosen meanwhile", async (_, changes) => {
  let answer = (_: LocalServers) => {};
  vi.mocked(api.getLocalServers).mockReturnValue(
    new Promise((resolve) => (answer = resolve)),
  );
  const onSettings = vi.fn();
  const { rerender } = render(page(onSettings));
  rerender(page(onSettings, changes));
  await act(async () => answer({ text: [llamaCpp], comfyui: [], speech: [] }));
  expect(screen.getByText("llama.cpp")).toBeInTheDocument();
  expect(onSettings).not.toHaveBeenCalled();
});

it("leaves a hosted service alone", async () => {
  running(llamaCpp);
  const onSettings = show({ text_provider: "gemini" });
  fireEvent.click(await screen.findByRole("button", { name: /Use llama.cpp/ }));
  expect(onSettings).toHaveBeenCalledTimes(1);
});

it("says that no model is running before a world is planned", async () => {
  running();
  const onSettings = show();
  expect(
    await screen.findByText(/No model server is running/),
  ).toBeInTheDocument();
  running(llamaCpp);
  fireEvent.click(screen.getByRole("button", { name: "Look again" }));
  await screen.findByText("llama.cpp");
  expect(onSettings).toHaveBeenCalledTimes(1);
});

it("looks again when someone comes back from starting a server", async () => {
  running();
  const onSettings = show();
  await screen.findByText(/No model server is running/);
  running(llamaCpp);
  fireEvent.focus(window);
  await screen.findByText("llama.cpp");
  expect(onSettings).toHaveBeenCalledTimes(1);
  // It has one now.
  vi.mocked(api.getLocalServers).mockClear();
  fireEvent.focus(window);
  expect(api.getLocalServers).not.toHaveBeenCalled();
});
