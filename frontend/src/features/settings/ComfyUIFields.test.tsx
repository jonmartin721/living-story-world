import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../../api/client";
import { ComfyUIFields } from "./ComfyUIFields";

vi.mock("../../api/client");

const node = (text: string, title?: string) => ({
  class_type: "CLIPTextEncode",
  inputs: { text },
  _meta: title ? { title } : undefined,
});
const own = JSON.stringify({ "1": node("old") });

const show = (workflow = "") => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(
    <ComfyUIFields
      address="http://127.0.0.1:8188"
      workflow={workflow}
      promptNode={workflow && "1"}
      onSave={onSave}
    />,
  );
  return onSave;
};
const importFile = (text: string) => {
  const file = new File([text], "workflow.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: async () => text });
  fireEvent.change(screen.getByLabelText("Import a workflow"), {
    target: { files: [file] },
  });
};

beforeEach(() => vi.resetAllMocks());

it("keeps the workflow when an import can't be used", async () => {
  const onSave = show(own);
  importFile("not a workflow");
  expect(await screen.findByRole("alert")).toHaveTextContent("API");
  expect(onSave).not.toHaveBeenCalled();
  expect(screen.getByRole("combobox")).toHaveValue("1");
});

it("saves a workflow with one text node right away", async () => {
  const onSave = show();
  importFile(own);
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      comfyui_workflow: own,
      comfyui_prompt_node: "1",
    }),
  );
});

it("asks which node gets the scene when there are several", async () => {
  const onSave = show();
  const workflow = JSON.stringify({
    "6": node("a harbor", "Positive"),
    "7": node("blurry", "Negative"),
  });
  importFile(workflow);
  const nodes = await screen.findByRole("combobox");
  expect(onSave).not.toHaveBeenCalled();
  fireEvent.change(nodes, { target: { value: "6" } });
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      comfyui_workflow: workflow,
      comfyui_prompt_node: "6",
    }),
  );
});

it("goes back to the built-in workflow", async () => {
  const onSave = show(own);
  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() =>
    expect(onSave).toHaveBeenCalledWith({
      comfyui_workflow: "",
      comfyui_prompt_node: "",
    }),
  );
});

it("says why ComfyUI could not be reached", async () => {
  vi.mocked(api.checkComfyUI).mockRejectedValue(new Error("Start ComfyUI"));
  show();
  fireEvent.click(screen.getByRole("button", { name: "Check" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Start ComfyUI");
  expect(api.checkComfyUI).toHaveBeenCalledWith("http://127.0.0.1:8188");
});

it.each([
  ["", true],
  [own, false],
])(
  "lists missing model files unless there is a workflow",
  async (workflow, listed) => {
    vi.mocked(api.checkComfyUI).mockResolvedValue({
      message: "Connected to ComfyUI",
      missing: ["flux2-vae.safetensors"],
    });
    show(workflow);
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Connected");
    expect(!!screen.queryByText("flux2-vae.safetensors")).toBe(listed);
  },
);
