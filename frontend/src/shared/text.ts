/**
 * The text without a difference between capital and small letters. The capitals come first,
 * because only then are "\u00df" and "ss" the same, as they are for the server.
 */
export const fold = (text: string) => text.toUpperCase().toLowerCase();
