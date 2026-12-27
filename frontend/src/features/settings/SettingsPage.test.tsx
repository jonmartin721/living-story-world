import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { api } from "../../api/client";
import type {
  LocalServer,
  LocalServers,
  ProviderOption,
  SettingsResponse,
  SettingsUpdateRequest,
} from "../../api/types";
import { FakeAudio } from "../../testing/fakeAudio";
import { settings } from "../../testing/samples";
import { SettingsPage } from "./SettingsPage";

vi.mock("../../api/client");

const service = (
  name: string,
  model: Partial<ProviderOption["models"][0]> = {},
): ProviderOption => ({
  name,
  url: "",
  models: [
    {
      id: "",
      name: "First installed model",
      note: "",
      input_price: null,
      output_price: null,
      ...model,
    },
  ],
});
const llamaCpp: LocalServer = {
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
const remote: LocalServer = {
  ...llamaCpp,
  name: "vLLM",
  base_url: "http://192.168.1.20:8000/v1",
  models: [
    { ...llamaCpp.models[0], id: "big-model", context_tokens: 65536 },
    { ...llamaCpp.models[0], id: "small-model" },
  ],
};
const onLlamaCpp = {
  text_provider: "local",
  local_base_url: llamaCpp.base_url,
  default_text_model: "story-model",
};
const kokoro = {
  name: "Kokoro",
  base_url: settings.speech_base_url,
  voices: [
    { id: "af_heart", name: "Heart", group: "American women" },
    { id: "bm_george", name: "George", group: "British men" },
  ],
};

const running = (servers: Partial<LocalServers>) =>
  vi
    .mocked(api.getLocalServers)
    .mockResolvedValue({ text: [], comfyui: [], speech: [], ...servers });

/** Shows a section and keeps what it saves, like the app does. */
const show = async (
  section: string,
  changes: Partial<SettingsResponse> = {},
) => {
  const onChange = vi.fn(async (_: SettingsUpdateRequest) => {});
  const onClearKeys = vi.fn().mockResolvedValue(undefined);
  let open = (_: string) => {};
  function Harness() {
    const [value, setValue] = useState({ ...settings, ...changes });
    const [shown, setShown] = useState(section);
    open = setShown;
    return (
      <SettingsPage
        settings={value}
        section={shown}
        onChange={async (change) => {
          setValue((before) => ({ ...before, ...change }));
          try {
            await onChange(change);
          } catch (error) {
            setValue(value);
            throw error;
          }
        }}
        onClearKeys={onClearKeys}
        onClose={vi.fn()}
      />
    );
  }
  const view = render(<Harness />);
  await act(async () => {});
  return {
    ...view,
    onChange,
    onClearKeys,
    open: (next: string) => act(() => open(next)),
  };
};
const press = (name: string | RegExp) =>
  act(async () => fireEvent.click(screen.getByRole("button", { name })));
const choose = (name: string, value: string) =>
  act(async () =>
    fireEvent.change(screen.getByRole("combobox", { name }), {
      target: { value },
    }),
  );
const enter = (field: HTMLElement, value: string) =>
  act(async () => {
    fireEvent.change(field, { target: { value } });
    fireEvent.blur(field);
  });

beforeEach(() => {
  vi.resetAllMocks();
  running({});
  vi.mocked(api.getProviders).mockResolvedValue({
    text: {
      gemini: {
        ...service("Google Gemini", {
          id: "gemini-current",
          name: "Current Gemini",
          input_price: 0.3,
          output_price: 2.5,
        }),
        billing: "free_tier",
      },
      local: service("Local server"),
      ollama: service("Ollama"),
    },
    image: {
      comfyui: service("ComfyUI", { id: "workflow" }),
      none: service("No pictures"),
    },
    reviewed_on: "2026-12-01",
  });
});

describe("the writing service", () => {
  it("saves another service with its own first model", async () => {
    const { onChange } = await show("writing", {
      default_text_model: "my-model",
    });
    expect(screen.getByRole("textbox", { name: "Model ID" })).toHaveValue(
      "my-model",
    );
    await choose("Service", "gemini");
    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      text_provider: "gemini",
      default_text_model: "gemini-current",
    });
    expect(screen.getByText("Saved")).toBeInTheDocument();
    expect(screen.getByText(/\$0\.3 for a million tokens/)).toBeInTheDocument();
    expect(screen.getByLabelText("Google Gemini API key")).toBeInTheDocument();
  });

  it("says when a change could not be saved", async () => {
    const { onChange } = await show("writing");
    onChange.mockRejectedValue(new Error("Disk is full"));
    await choose("Service", "gemini");
    expect(screen.getByRole("alert")).toHaveTextContent("Disk is full");
    expect(screen.queryByText("Saved")).toBeNull();
    expect(screen.getByRole("combobox", { name: "Service" })).toHaveValue(
      "ollama",
    );
  });

  it("saves typed text when its field is left", async () => {
    const { onChange } = await show("writing");
    const field = screen.getByRole("textbox", {
      name: "Instructions for every world",
    });
    fireEvent.change(field, { target: { value: "More dialogue" } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.blur(field);
    await waitFor(() =>
      expect(onChange).toHaveBeenCalledExactlyOnceWith({
        global_instructions: "More dialogue",
      }),
    );
  });

  it("keeps typed text that could not be saved", async () => {
    const { onChange } = await show("writing", {
      global_instructions: "Less rain",
    });
    const field = screen.getByRole("textbox", {
      name: "Instructions for every world",
    });
    onChange.mockRejectedValueOnce(new Error("Disk is full"));
    await enter(field, "More dialogue");
    expect(screen.getByRole("alert")).toHaveTextContent("Disk is full");
    expect(field).toHaveValue("More dialogue");
    await act(async () => fireEvent.blur(field));
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(screen.getByText("Saved")).toBeInTheDocument();
  });

  it("saves an address once when Enter is pressed", async () => {
    vi.mocked(api.checkLocalModels).mockResolvedValue(remote);
    const { onChange } = await show("writing", onLlamaCpp);
    const field = screen.getByLabelText(/Server address/);
    fireEvent.change(field, { target: { value: remote.base_url } });
    await act(async () => {
      fireEvent.keyDown(field, { key: "Enter" });
      fireEvent.blur(field);
    });
    expect(api.checkLocalModels).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(field).toHaveValue(remote.base_url);
  });

  it("saves typed text when the page is left with the browser", async () => {
    const { onChange, unmount } = await show("writing");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Instructions for every world" }),
      { target: { value: "More dialogue" } },
    );
    unmount();
    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      global_instructions: "More dialogue",
    });
  });

  it("can load the list of services again", async () => {
    vi.mocked(api.getProviders).mockRejectedValueOnce(new Error("Try later"));
    await show("writing");
    expect(screen.getByRole("alert")).toHaveTextContent("Try later");
    await press("Try again");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("combobox", { name: "Service" })).toBeEnabled();
  });
});

describe("local model servers", () => {
  it("switches to one that is running and warns about its small context", async () => {
    running({ text: [llamaCpp] });
    const { onChange } = await show("writing", {
      local_context_tokens: 65536,
    });
    await press("Use llama.cpp at 127.0.0.1:8080");
    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      ...onLlamaCpp,
      local_context_tokens: 0,
    });
    expect(screen.getByText("In use")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Model" })).toHaveValue(
      "story-model",
    );
    expect(
      screen.getByRole("option", { name: "Automatic, 4,096 tokens" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/forgets earlier parts/)).toHaveTextContent(
      "llama.cpp gives this model only 4,096 tokens",
    );
  });

  it("is only looked for by someone who writes with one", async () => {
    const { onChange } = await show("writing", { text_provider: "gemini" });
    expect(screen.queryByText(/No model server answered/)).toBeNull();
    await choose("Service", "local");
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/No model server answered/)).toBeInTheDocument();
    running({ text: [llamaCpp] });
    await press("Look again");
    expect(
      screen.getByRole("button", { name: /Use llama.cpp/ }),
    ).toBeInTheDocument();
  });

  it("saves the full address that answered and lists its models", async () => {
    vi.mocked(api.checkLocalModels).mockResolvedValue(remote);
    const { onChange } = await show("writing", onLlamaCpp);
    await enter(
      screen.getByRole("textbox", { name: "Server address" }),
      "http://192.168.1.20:8000",
    );
    expect(
      screen.getByText("Connected to vLLM, 2 models"),
    ).toBeInTheDocument();
    // The model of the server before it isn't there.
    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      local_base_url: remote.base_url,
      default_text_model: "",
    });
    expect(screen.getByText("In use")).toBeInTheDocument();
    await choose("Model", "small-model");
    expect(onChange).toHaveBeenLastCalledWith({
      text_provider: "local",
      default_text_model: "small-model",
    });
  });

  it("keeps an address that doesn't answer yet", async () => {
    vi.mocked(api.checkLocalModels).mockRejectedValue(new Error("No answer"));
    const { onChange } = await show("writing", onLlamaCpp);
    await enter(
      screen.getByRole("textbox", { name: /Server address/ }),
      remote.base_url,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("No answer");
    // The model of the server before it may not be there.
    expect(onChange).toHaveBeenCalledWith({
      local_base_url: remote.base_url,
      default_text_model: "",
    });
  });

  it("stops listing one that no longer answers", async () => {
    running({ text: [llamaCpp] });
    vi.mocked(api.checkLocalModels).mockRejectedValue(new Error("No answer"));
    await show("writing", onLlamaCpp);
    expect(screen.getByText("In use")).toBeInTheDocument();
    await press("Check");
    expect(screen.queryByText("In use")).toBeNull();
  });

  it("warns about the only model even when another name is saved", async () => {
    running({ text: [llamaCpp] });
    await show("writing", { ...onLlamaCpp, default_text_model: "last-weeks" });
    expect(screen.getByText(/forgets earlier parts/)).toBeInTheDocument();
  });
});

describe("pictures", () => {
  it("can use a running ComfyUI", async () => {
    running({ comfyui: ["http://127.0.0.1:8188"] });
    const { onChange } = await show("pictures");
    expect(screen.queryByLabelText("ComfyUI address")).toBeNull();
    await press("Use ComfyUI at 127.0.0.1:8188");
    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      image_provider: "comfyui",
      comfyui_base_url: "http://127.0.0.1:8188",
      default_image_model: "workflow",
    });
    expect(
      screen.getByRole("textbox", { name: /ComfyUI address/ }),
    ).toHaveValue("http://127.0.0.1:8188");
  });
});

describe("narration", () => {
  it("saves a voice and plays a sample of it", async () => {
    vi.stubGlobal("Audio", function (this: FakeAudio) {
      return new FakeAudio();
    });
    try {
      running({ speech: [kokoro] });
      const { onChange } = await show("narration");
      expect(screen.getByRole("combobox", { name: "Voice" })).toHaveValue(
        "af_heart",
      );
      expect(screen.queryByRole("link", { name: "How to get Kokoro" })).toBeNull();
      await choose("Voice", "bm_george");
      expect(onChange).toHaveBeenCalledWith({ speech_voice: "bm_george" });
      await press("Play sample");
      expect(FakeAudio.latest.paused).toBe(false);
      expect(screen.getByRole("button", { name: "Playing" })).toBeDisabled();
      act(() => FakeAudio.latest.onended!());
      expect(screen.getByRole("button", { name: "Play sample" })).toBeEnabled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("drops a voice that another server doesn't have", async () => {
    const other = {
      name: "Speech server",
      base_url: "http://192.168.1.20:8880/v1",
      voices: [{ id: "alloy", name: "alloy", group: "" }],
    };
    vi.mocked(api.checkSpeech).mockResolvedValue(other);
    const { onChange } = await show("narration", { speech_voice: "bm_george" });
    expect(
      screen.getByRole("link", { name: "How to get Kokoro" }),
    ).toBeInTheDocument();
    await enter(
      screen.getByRole("textbox", { name: /Speech server address/ }),
      "192.168.1.20:8880",
    );
    expect(onChange.mock.calls).toEqual([
      [{ speech_voice: "" }],
      [{ speech_base_url: other.base_url }],
    ]);
    expect(screen.getByRole("combobox", { name: "Voice" })).toHaveValue("alloy");
  });
});

describe("API keys", () => {
  it("saves one and clears its field", async () => {
    const { onChange } = await show("keys");
    const field = screen.getByLabelText("Google Gemini API key");
    fireEvent.change(field, { target: { value: " secret " } });
    await press("Save key for Google Gemini");
    expect(onChange).toHaveBeenCalledWith({ gemini_api_key: "secret" });
    expect(field).toHaveValue("");
  });

  it("shows which ones come from the environment", async () => {
    await show("keys", {
      has_openai_key: true,
      has_gemini_key: true,
      key_variables: { openai: "OPENAI_API_KEY" },
    });
    const openai = screen.getByLabelText("OpenAI API key");
    expect(openai).toBeDisabled();
    expect(openai).toHaveAttribute("placeholder", "Set by OPENAI_API_KEY");
    expect(screen.getByLabelText("Google Gemini API key")).toBeEnabled();
    await press("Delete all keys");
    expect(
      screen.getByText("Keys set in the environment stay."),
    ).toBeInTheDocument();
  });

  it("asks before it deletes them", async () => {
    const { onClearKeys } = await show("keys", { has_gemini_key: true });
    await press("Delete all keys");
    await press("Cancel");
    expect(onClearKeys).not.toHaveBeenCalled();
    await press("Delete all keys");
    await press("Delete keys");
    expect(onClearKeys).toHaveBeenCalledOnce();
  });
});

it("has the licenses of the packages in the app", async () => {
  await show("display");
  expect(screen.getByRole("link", { name: "Licenses" })).toHaveAttribute(
    "href",
    "/licenses.txt",
  );
});

it("saves how new worlds start", async () => {
  const { onChange, open } = await show("worlds");
  expect(
    screen.getByText("Worlds are saved in C:\\Stories\\worlds"),
  ).toBeInTheDocument();
  await choose("Story type", "gothic-horror");
  expect(onChange).toHaveBeenCalledWith({ default_preset: "gothic-horror" });
  await choose("Art style", "gouache");
  expect(onChange).toHaveBeenCalledWith({ default_style_pack: "gouache" });
  open("display");
  await act(async () => fireEvent.click(screen.getByLabelText("Georgia")));
  expect(onChange).toHaveBeenLastCalledWith({ reader_font_family: "georgia" });
});
