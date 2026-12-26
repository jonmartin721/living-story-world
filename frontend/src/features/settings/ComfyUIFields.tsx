import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import { AddressField, type SaveSettings } from "./fields";

type WorkflowNode = {
  class_type: string;
  inputs: Record<string, unknown>;
  _meta?: { title?: string };
};

function promptNodes(workflow: string) {
  try {
    const nodes = JSON.parse(workflow) as Record<string, WorkflowNode>;
    return Object.entries(nodes).filter(
      ([, node]) => typeof node.inputs?.text === "string",
    );
  } catch {
    return [];
  }
}

export function ComfyUIFields({
  address,
  workflow,
  promptNode,
  onSave,
}: {
  address: string;
  workflow: string;
  promptNode: string;
  onSave: SaveSettings;
}) {
  const [missing, setMissing] = useState<string[]>([]);
  const [error, setError] = useState("");
  // A workflow with several text nodes is saved once one of them is chosen.
  const [imported, setImported] = useState("");
  const nodes = promptNodes(imported || workflow);

  const saveWorkflow = async (text: string, node: string) => {
    setError("");
    try {
      await onSave({ comfyui_workflow: text, comfyui_prompt_node: node });
      setImported("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  };
  const importFile = async (file: File) => {
    setError("");
    if (file.size > 1000000) {
      setError("Choose a workflow smaller than 1 MB.");
      return;
    }
    const text = await file.text();
    const options = promptNodes(text);
    if (!options.length)
      setError("Use Export (API) in ComfyUI and include a text prompt node.");
    else if (options.length === 1) await saveWorkflow(text, options[0][0]);
    else setImported(text);
  };

  return (
    <>
      <AddressField
        label="ComfyUI address"
        value={address}
        check={async (wanted) => {
          setMissing([]);
          const result = await api.checkComfyUI(wanted);
          setMissing(result.missing);
          return { base_url: wanted, message: result.message };
        }}
        onSave={(comfyui_base_url) => onSave({ comfyui_base_url })}
      />
      {!workflow && !!missing.length && (
        <div role="alert" className="note note--warning">
          FLUX.2 klein 4B is not complete. ComfyUI still needs:
          <ul>
            {missing.map((file) => (
              <li key={file}>{file}</li>
            ))}
          </ul>
          <a
            className="link"
            href="https://github.com/jonmartin721/living-story-world#local-illustrations"
            target="_blank"
            rel="noreferrer"
          >
            Where to get them
            <ExternalLink />
          </a>
        </div>
      )}
      <div className="field">
        <span className="field__label">Workflow</span>
        <div className="field__row">
          <span className="grow">
            {workflow || imported ? "Your own" : "Built in, FLUX.2 klein 4B"}
          </span>
          <label className="button button--quiet">
            Import a workflow
            <input
              type="file"
              className="visually-hidden"
              accept=".json,application/json"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void importFile(file);
                event.target.value = "";
              }}
            />
          </label>
          {(workflow || imported) && (
            <button
              type="button"
              className="button button--quiet"
              onClick={() => {
                setImported("");
                if (workflow) void saveWorkflow("", "");
              }}
            >
              Remove
            </button>
          )}
        </div>
        {!!nodes.length && (
          <label>
            Node for the scene
            <select
              value={imported ? "" : promptNode}
              onChange={(event) =>
                void saveWorkflow(imported || workflow, event.target.value)
              }
            >
              <option value="" disabled>
                Choose the positive prompt
              </option>
              {nodes.map(([id, node]) => (
                <option key={id} value={id}>
                  {node._meta?.title ?? node.class_type} {id}:{" "}
                  {String(node.inputs.text).slice(0, 50)}
                </option>
              ))}
            </select>
          </label>
        )}
        {workflow && (
          <p className="note">
            Only the built-in workflow draws characters from their portraits.
          </p>
        )}
        {error && (
          <p role="alert" className="note note--warning">
            {error}
          </p>
        )}
      </div>
    </>
  );
}
