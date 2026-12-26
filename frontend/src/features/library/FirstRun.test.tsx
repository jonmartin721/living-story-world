import { fireEvent, render, screen } from "@testing-library/react";
import { api } from "../../api/client";
import type { LocalServer, SettingsResponse } from "../../api/types";
import { settings } from "../../testing/samples";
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
const running = (...text: LocalServer[]) =>
  vi
    .mocked(api.getLocalServers)
    .mockResolvedValue({ text, comfyui: [], speech: [] });
const show = (changes: Partial<SettingsResponse> = {}) => {
  const onSettings = vi.fn();
  render(
    <FirstRun settings={{ ...settings, ...changes }} onSettings={onSettings} />,
  );
  return onSettings;
};

it("takes the server that answers when the one in use doesn't", async () => {
  running({ ...llamaCpp, name: "Empty", models: [] }, llamaCpp);
  const onSettings = show();
  await screen.findByText("llama.cpp");
  expect(onSettings).toHaveBeenCalledExactlyOnceWith({
    text_provider: "local",
    local_base_url: "http://127.0.0.1:8080/v1",
    default_text_model: "story-model",
  });
});

it("changes nothing when the one in use answers", async () => {
  running(llamaCpp, {
    ...llamaCpp,
    provider: "ollama",
    name: "Ollama",
    base_url: settings.ollama_base_url!,
  });
  const onSettings = show();
  expect(await screen.findByText("In use")).toBeInTheDocument();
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
