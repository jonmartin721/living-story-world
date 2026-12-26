/** Browser storage that may be full, blocked or damaged. */
export function readSaved<T>(
  key: string,
  isValid: (value: unknown) => boolean,
  storage: () => Storage = () => localStorage,
) {
  try {
    const value: unknown = JSON.parse(storage().getItem(key) ?? "null");
    if (isValid(value)) return value as T;
  } catch {
    /* Use the default. */
  }
  return null;
}

export function save(
  key: string,
  value: unknown,
  storage: () => Storage = () => localStorage,
) {
  try {
    storage().setItem(key, JSON.stringify(value));
  } catch {
    /* It still works until the page is closed. */
  }
}
