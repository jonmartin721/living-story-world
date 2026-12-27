import { useEffect, useState } from "react";
import { Confirmation } from "../components/Dialog";
import { holdPage, letGoOfPage } from "./useRoute";

/** Asks before a form with changes is left. */
export function useUnsavedChanges(dirty: boolean, onClose: () => void) {
  const [leave, setLeave] = useState<(() => void) | null>(null);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const letGo = holdPage((run) => setLeave(() => run));
    window.addEventListener("beforeunload", warn);
    return () => {
      letGo();
      window.removeEventListener("beforeunload", warn);
    };
  }, [dirty]);
  const confirmation = leave && (
    <Confirmation
      title="Leave without saving?"
      action="Discard changes"
      keep="Keep editing"
      onClose={() => setLeave(null)}
      onConfirm={() => {
        letGoOfPage();
        leave();
      }}
    >
      Your changes have not been saved.
    </Confirmation>
  );
  return {
    close: () => (dirty ? setLeave(() => onClose) : onClose()),
    confirmation,
  };
}
