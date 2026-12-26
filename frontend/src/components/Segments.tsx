import { useId, type ReactNode } from "react";

export type Option<T extends string> = {
  value: T;
  label: string;
  /** Shown instead of the label. */
  show?: ReactNode;
};

/** A choice of one from a few, all in view. */
export function Segments<T extends string>({
  label,
  options,
  value,
  onChange,
  className = "segments",
}: {
  label: string;
  options: Option<T>[];
  value: T;
  onChange: (value: T) => void;
  className?: string;
}) {
  const name = useId();
  return (
    <div className={className} role="radiogroup" aria-label={label}>
      {options.map((option) => (
        <label key={option.value}>
          <input
            type="radio"
            name={name}
            aria-label={option.label}
            checked={value === option.value}
            onChange={() => onChange(option.value)}
          />
          {option.show ?? <span>{option.label}</span>}
        </label>
      ))}
    </div>
  );
}
