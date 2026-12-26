/** Whether a key is meant for the page, not for a field, a dialog or the browser. */
export const isForPage = (event: KeyboardEvent) =>
  !event.ctrlKey &&
  !event.metaKey &&
  !event.altKey &&
  !(event.target as Element).closest?.("input, textarea, select, dialog") &&
  !document.querySelector("dialog[open]");
