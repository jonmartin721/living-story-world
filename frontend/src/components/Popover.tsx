import { useEffect, useRef, useState, type ReactNode } from "react";

/** A button that opens a panel. Escape, a click elsewhere or leaving it with Tab closes the panel. */
export function Popover({
  label,
  button,
  className = "",
  buttonClass = "icon-button",
  children,
}: {
  label: string;
  button: ReactNode;
  className?: string;
  buttonClass?: string;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    // What was clicked is gone with the panel.
    trigger.current!.focus({ preventScroll: true });
  };
  const isInside = (target: EventTarget | null) =>
    root.current!.contains(target as Node | null);

  useEffect(() => {
    if (!open) return;
    const press = (event: PointerEvent) => {
      if (!isInside(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", press);
    return () => document.removeEventListener("pointerdown", press);
  }, [open]);

  return (
    <div
      ref={root}
      className={`popover ${className}`}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.stopPropagation();
        close();
      }}
      onBlur={(event) => {
        if (event.relatedTarget && !isInside(event.relatedTarget))
          setOpen(false);
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={buttonClass}
        aria-label={label}
        title={label}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {button}
      </button>
      {open && (
        <div className="popover__panel">{children(close)}</div>
      )}
    </div>
  );
}
