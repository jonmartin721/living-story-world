import { Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, voiceSample } from "../../api/client";
import type { SpeechServer } from "../../api/types";
import { VoiceSelect } from "../narration/VoiceSelect";
import { AddressField, type SaveSettings } from "./fields";

export function SpeechFields({
  address,
  voice,
  server,
  onSave,
  onChecked,
}: {
  address: string;
  voice: string;
  /** Unset until the address has answered. */
  server?: SpeechServer;
  onSave: SaveSettings;
  onChecked: (server?: SpeechServer) => void;
}) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => () => audio.current?.pause(), []);

  const play = () => {
    audio.current?.pause();
    const sample = new Audio(voiceSample(voice || server!.voices[0].id));
    audio.current = sample;
    setError("");
    setPlaying(true);
    sample.onended = () => setPlaying(false);
    sample.play().catch((reason: Error) => {
      if (audio.current !== sample || reason.name === "AbortError") return;
      setPlaying(false);
      setError("The sample could not be played.");
    });
  };

  return (
    <>
      <AddressField
        label="Speech server address"
        value={address}
        check={async (wanted) => {
          try {
            const found = await api.checkSpeech(wanted);
            onChecked(found);
            if (voice && !found.voices.some(({ id }) => id === voice))
              await onSave({ speech_voice: "" });
            return {
              base_url: found.base_url,
              message: `Connected to ${found.name}`,
            };
          } catch (reason) {
            onChecked(undefined);
            throw reason;
          }
        }}
        onSave={(speech_base_url) => onSave({ speech_base_url })}
      />
      {!!server?.voices.length && (
        <div className="field">
          <label>
            Voice
            <span className="field__row">
              <VoiceSelect
                aria-label="Voice"
                voices={server.voices}
                value={voice}
                onChange={(value) => void onSave({ speech_voice: value })}
              />
              <button
                type="button"
                className="button button--quiet"
                disabled={playing}
                onClick={play}
              >
                <Volume2 />
                {playing ? "Playing" : "Play sample"}
              </button>
            </span>
          </label>
          {error && (
            <p role="alert" className="note note--warning">
              {error}
            </p>
          )}
        </div>
      )}
    </>
  );
}
