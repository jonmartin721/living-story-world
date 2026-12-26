import { ExternalLink } from "lucide-react";
import { useId, useState } from "react";
import type { ProviderOption, SettingsResponse } from "../../api/types";
import { connectionOf } from "./connections";
import { KeyField, useTyped, type SaveSettings } from "./fields";

const billing: Record<string, string> = {
  free_tier: ", free tier",
  paid: ", paid",
  free: ", free",
};
const onThisNetwork = ["local", "ollama", "comfyui"];

/** Which service does the work, with which model and which key. */
export function ServiceFields({
  options,
  provider,
  model,
  settings,
  reviewedOn,
  onChange,
  onSave,
}: {
  options: Record<string, ProviderOption>;
  provider: string;
  model: string;
  settings: SettingsResponse;
  /** The day the prices were looked up. */
  reviewedOn: string;
  /** Resolves to whether it could be saved. */
  onChange: (provider: string, model: string) => Promise<boolean>;
  onSave: SaveSettings;
}) {
  const id = useId();
  const [other, setOther] = useState(false);
  const service = options[provider];
  const known = service?.models.find((item) => item.id === model);
  const local = onThisNetwork.includes(provider);
  const connection = local ? undefined : connectionOf(provider);
  const typed = useTyped(model, (value) => onChange(provider, value.trim()));
  const custom = other || !known;
  return (
    <>
      <label>
        Service
        <select
          value={provider}
          onChange={(event) => {
            setOther(false);
            const next = event.target.value;
            void onChange(next, options[next].models[0]?.id ?? "");
          }}
        >
          {!service && <option value={provider}>{provider || "Choose"}</option>}
          {Object.entries(options).map(([key, option]) => (
            <option key={key} value={key}>
              {option.name}
              {billing[option.billing ?? ""]}
            </option>
          ))}
        </select>
      </label>
      {connection && (
        <KeyField
          key={connection.id}
          connection={connection}
          saved={!!settings[connection.status]}
          onSave={onSave}
        />
      )}
      {service && provider !== "none" && provider !== "comfyui" && (
        <div className="field">
          <label htmlFor={id}>Model</label>
          <select
            id={id}
            value={custom ? "other" : model}
            onChange={(event) => {
              const next = event.target.value;
              setOther(next === "other");
              if (next !== "other") void onChange(provider, next);
            }}
          >
            {service.models.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
            <option value="other">Another model</option>
          </select>
          {custom && (
            <label>
              Model ID
              <input spellCheck={false} maxLength={500} {...typed} />
            </label>
          )}
          {known && (
            <p className="note">
              {known.note}
              {known.input_price !== null && !local && (
                <>
                  <br />${known.input_price} for a million tokens in and $
                  {known.output_price} for a million out, as of {reviewedOn}
                </>
              )}
            </p>
          )}
        </div>
      )}
      {!!service?.url && (
        <a className="link" href={service.url} target="_blank" rel="noreferrer">
          {local ? "Setup guide" : "Models and pricing"}
          <ExternalLink />
        </a>
      )}
    </>
  );
}
