import { X } from "lucide-react";
import { useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import type { Toast } from "../hooks/useToastQueue";
import { IconButton } from "./IconButton";

export function ToastShelf({
  toasts,
  onDismiss,
}: {
  toasts: Toast[];
  onDismiss: (id: string) => void;
}) {
  const [container, setContainer] = useState<Element>(document.body);
  useLayoutEffect(() => {
    const dialogs = document.querySelectorAll("dialog[open]");
    // Native modal dialogs sit above every normal stacking context.
    setContainer(dialogs[dialogs.length - 1] ?? document.body);
  });

  return createPortal(
    <div className="toasts" aria-live="polite">
      {toasts.map(({ id, tone, message, action }) => (
        <div
          key={id}
          className={`toast toast--${tone}`}
          role={tone === "error" ? "alert" : undefined}
        >
          <span>{message}</span>
          {action && (
            <button
              type="button"
              className="link"
              onClick={() => {
                onDismiss(id);
                action.run();
              }}
            >
              {action.label}
            </button>
          )}
          <IconButton icon={X} label="Dismiss" onClick={() => onDismiss(id)} />
        </div>
      ))}
    </div>,
    container,
  );
}
