import type { ReactNode } from "react";
import type { ChapterOptions } from "../../api/types";
import { ChapterOptionsRow } from "./ChapterOptionsRow";

/** A field for the reader's own words, with the options for the chapter they lead to. */
export function Composer({
  label,
  value,
  onChange,
  onSubmit,
  onCancel,
  required = false,
  autoFocus = false,
  options,
  canDraw,
  length,
  onOptions,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  /** Called for Escape. */
  onCancel?: () => void;
  required?: boolean;
  autoFocus?: boolean;
  options: ChapterOptions;
  canDraw: boolean;
  /** Whether the length can be chosen. */
  length?: boolean;
  onOptions: (options: ChapterOptions) => void;
  /** The buttons at the end. */
  children: ReactNode;
}) {
  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        if (!required || value.trim()) onSubmit();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") onCancel?.();
      }}
    >
      <textarea
        rows={1}
        maxLength={2000}
        aria-label={label}
        placeholder={label}
        autoFocus={autoFocus}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (
            event.key !== "Enter" ||
            event.shiftKey ||
            event.nativeEvent.isComposing
          )
            return;
          event.preventDefault();
          event.currentTarget.form!.requestSubmit();
        }}
      />
      <div className="composer__row">
        <ChapterOptionsRow
          options={options}
          canDraw={canDraw}
          length={length}
          onChange={onOptions}
        />
        <span className="composer__end">{children}</span>
      </div>
    </form>
  );
}
