import { useEffect, useRef, useState } from "react";
import { Confirmation } from "../components/Dialog";
import { holdPage, letGoOfPage } from "./useRoute";

/** Asks before a form with changes is left. */
export function useUnsavedChanges(dirty: boolean) {
  const [left, setLeft] = useState<{
    run: () => void;
    letGo: () => void;
  } | null>(null);
  const letGo = useRef(() => {});
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    letGo.current = holdPage((run) => setLeft({ run, letGo: letGoOfPage }));
    window.addEventListener("beforeunload", warn);
    return () => {
      letGo.current();
      window.removeEventListener("beforeunload", warn);
    };
  }, [dirty]);
  const confirmation = left && (
    <Confirmation
      title="Leave without saving?"
      action="Discard changes"
      keep="Keep editing"
      onClose={() => setLeft(null)}
      onConfirm={() => {
        left.letGo();
        left.run();
      }}
    >
      Your changes have not been saved.
    </Confirmation>
  );
  return {
    /** Leaves this form only. Others on the page can have changes too. */
    leave: (run: () => void) =>
      dirty ? setLeft({ run, letGo: () => letGo.current() }) : run(),
    confirmation,
  };
}
