import { fold } from "../../shared/text";

const comparable = (text: string) =>
  fold(text)
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201c\u201d]/g, '"');

/** Where the words are. Case and straight or curly quotes make no difference, as in the server's search. */
export function findWords(text: string, words: string) {
  // One letter at a time, because "\u00df" becomes two and would move everything after it.
  let folded = "";
  const starts: number[] = [];
  let position = 0;
  for (const letter of text) {
    const next = comparable(letter);
    for (let index = 0; index < next.length; index++) starts.push(position);
    folded += next;
    position += letter.length;
  }
  const wanted = [...words].map(comparable).join("");
  const found = wanted ? folded.indexOf(wanted) : -1;
  if (found < 0) return undefined;
  const last = starts[found + wanted.length - 1];
  const end = starts.find((start) => start > last) ?? text.length;
  return { start: starts[found], end };
}
