const comparable = (text: string) =>
  text
    .toLowerCase()
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201c\u201d]/g, '"');

/** Where the words start, or -1. Case and straight or curly quotes make no difference, as in the server's search. */
export const findWords = (text: string, words: string) =>
  comparable(text).indexOf(comparable(words));
