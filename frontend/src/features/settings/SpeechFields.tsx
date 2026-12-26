import { useState } from "react";
import { api } from "../../api/client";
import type { SettingsUpdateRequest, SpeechServer } from "../../api/types";
import { VoiceSelect } from "../narration/VoiceSelect";

export function SpeechFields({
  address,
  voice,
  server,
  onChange,
  onChecked,
}: {
  address: string;
  voice: string;
  /** Unset until the address has answered. */
  server?: SpeechServer;
  onChange: (key: keyof SettingsUpdateRequest, value: string) => void;
  onChecked: (server?: SpeechServer) => void;
}) {
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  return (
    <div className="local-connection field-stack">
      <label>
        Speech server address
        <input
          type="url"
          value={address}
          disabled={checking}
          onChange={(e) => {
            onChange("speech_base_url", e.target.value);
            setError("");
          }}
        />
      </label>
      <button
        type="button"
        className="button button--ghost"
        disabled={checking}
        onClick={async () => {
          setChecking(true);
          setError("");
          try {
            const found = await api.checkSpeech(address);
            // The server may answer at a longer address than the one typed in.
            onChange("speech_base_url", found.base_url);
            if (!found.voices.some(({ id }) => id === voice))
              onChange("speech_voice", "");
            onChecked(found);
          } catch (e) {
            onChecked(undefined);
            setError((e as Error).message);
          } finally {
            setChecking(false);
          }
        }}
      >
        {checking ? "Checking..." : "Check speech connection"}
      </button>
      {server && (
        <label>
          Voice
          <VoiceSelect
            voices={server.voices}
            value={voice}
            onChange={(value) => onChange("speech_voice", value)}
          />
        </label>
      )}
      {error && (
        <p role="alert" className="inline-error">
          {error}
        </p>
      )}
    </div>
  );
}
