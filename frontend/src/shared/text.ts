/** Only then are "\u00df", its capital "\u1e9e" and "ss" the same, as they are for the server. */
const foldLetter = (letter: string) =>
  letter.toLowerCase().toUpperCase().toLowerCase();

/**
 * The text without a difference between capital and small letters. It goes letter by letter,
 * because a Greek "\u03a3" is another small letter at the end of a word. The Turkish "\u0131"
 * would become an "i", which is another letter.
 */
export const fold = (text: string) =>
  Array.from(text, (letter) =>
    letter === "\u0131" ? letter : foldLetter(letter),
  ).join("");
