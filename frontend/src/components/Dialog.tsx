import { X } from "lucide-react";
import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { IconButton } from "./IconButton";

type Props = {
  title: string;
  children: ReactNode;
  onClose: () => void;
  className?: string;
};

/** A native dialog that gives the focus back when it is gone. It doesn't get the styles of what opens it. */
export function Modal({
  className = "",
  onClose,
  children,
  ...labels
}: Omit<Props, "title"> & {
  "aria-label"?: string;
  "aria-labelledby"?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    const previousFocus = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected)
        previousFocus.focus({ preventScroll: true });
    };
  }, []);
  return createPortal(
    <dialog
      ref={ref}
      className={`dialog ${className}`}
      {...labels}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onKeyDown={(event) => event.stopPropagation()}
      onClick={(event) => {
        // The area around the dialog belongs to it.
        if (event.target === ref.current) onClose();
      }}
    >
      {children}
    </dialog>,
    document.body,
  );
}

export function Dialog({ title, children, onClose, className }: Props) {
  const titleId = useId();
  return (
    <Modal className={className} aria-labelledby={titleId} onClose={onClose}>
      <div className="dialog__content">
        <header className="dialog__header">
          <h2 id={titleId}>{title}</h2>
          <IconButton icon={X} label="Close" onClick={onClose} />
        </header>
        {children}
      </div>
    </Modal>
  );
}

export function Confirmation({
  title,
  children,
  action,
  keep = "Cancel",
  harmless = false,
  onConfirm,
  onClose,
}: {
  title: string;
  children?: ReactNode;
  action: string;
  keep?: string;
  /** Nothing is lost by it. */
  harmless?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog title={title} onClose={onClose}>
      {children && <p>{children}</p>}
      <div className="dialog__actions">
        <button type="button" className="button button--quiet" onClick={onClose}>
          {keep}
        </button>
        <button
          type="button"
          className={harmless ? "button" : "button button--danger"}
          onClick={() => {
            onConfirm();
            onClose();
          }}
        >
          {action}
        </button>
      </div>
    </Dialog>
  );
}
