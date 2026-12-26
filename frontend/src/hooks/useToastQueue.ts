import { useCallback, useState } from "react";

export type Toast = {
  id: string;
  tone: "neutral" | "error";
  message: string;
  action?: { label: string; run: () => void };
};

export type PushToast = (
  message: string,
  options?: Partial<Pick<Toast, "tone" | "action">>,
) => void;

let count = 0;

/** Short messages. Errors stay until they are dismissed. */
export function useToastQueue() {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismissToast = useCallback((id: string) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const pushToast: PushToast = useCallback(
    (message, { tone = "neutral", action } = {}) => {
      const id = `toast-${++count}`;
      setToasts((current) => [
        ...current.filter((toast) => toast.message !== message),
        { id, tone, message, action },
      ]);
      if (tone !== "error")
        window.setTimeout(() => dismissToast(id), action ? 8000 : 4000);
    },
    [dismissToast],
  );

  return { toasts, pushToast, dismissToast };
}
