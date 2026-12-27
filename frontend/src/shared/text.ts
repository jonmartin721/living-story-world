/**
 * The text without a difference between capital and small letters. The capitals come first,
 * because only then are "\u00df" and "ss" the same, as they are for the server. The Turkish
 * "\u0131" would become an "i", which is another letter.
 */
export const fold = (text: string) =>
  text.replace(/[^\u0131]+/g, (part) => part.toUpperCase().toLowerCase());
