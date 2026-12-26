import type { SelectHTMLAttributes } from "react";
import type { Voice } from "../../api/types";

/** The voices of a speech server. An empty value stands for the first one. */
export function VoiceSelect({
  voices,
  value,
  onChange,
  ...props
}: {
  voices: Voice[];
  value: string;
  onChange: (voice: string) => void;
} & Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange">) {
  const groups = [...new Set(voices.map((voice) => voice.group))];
  const options = (group: string) =>
    voices
      .filter((voice) => voice.group === group)
      .map((voice) => (
        <option key={voice.id} value={voice.id}>
          {voice.name}
        </option>
      ));
  return (
    <select
      {...props}
      value={value || voices[0]?.id}
      onChange={(event) => onChange(event.target.value)}
    >
      {value && !voices.some((voice) => voice.id === value) && (
        <option value={value}>{value}</option>
      )}
      {groups.map((group) =>
        group ? (
          <optgroup key={group} label={group}>
            {options(group)}
          </optgroup>
        ) : (
          options(group)
        ),
      )}
    </select>
  );
}
