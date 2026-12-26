import { findWords } from "../search/findWords";

/** The text on the page, with the place of each of its characters. */
function readPage(body: Node) {
  let text = "";
  const places: [Text, number][] = [];
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode as Text;
    for (let index = 0; index < node.data.length; index++) {
      // Line breaks in a paragraph are shown as spaces.
      const space = /\s/.test(node.data[index]);
      if (space && (!text || text.endsWith(" "))) continue;
      text += space ? " " : node.data[index];
      places.push([node, index]);
    }
  }
  const rangeOf = (start: number, length: number) => {
    const range = document.createRange();
    range.setStart(...places[start]);
    const [node, index] = places[start + length - 1];
    range.setEnd(node, index + 1);
    return range;
  };
  return { text, rangeOf };
}

/** Finds each sentence in the page. The ones that are not there are undefined. */
export function findSentences(body: Node, sentences: string[]) {
  const { text, rangeOf } = readPage(body);
  let from = 0;
  return sentences.map((sentence) => {
    const start = text.indexOf(sentence, from);
    if (start < 0) return undefined;
    from = start + sentence.length;
    return rangeOf(start, sentence.length);
  });
}

/** Finds the first passage with these words. */
export function findPassage(body: Node, wanted: string) {
  const { text, rangeOf } = readPage(body);
  const words = wanted.trim().replace(/\s+/g, " ");
  const start = findWords(text, words);
  return words && start >= 0 ? rangeOf(start, words.length) : undefined;
}

/** Marks a passage without changing the page. Older browsers show no mark. */
export function mark(name: "narration" | "found", range: Range | undefined) {
  if (!("highlights" in CSS)) return;
  if (range) CSS.highlights.set(name, new Highlight(range));
  else CSS.highlights.delete(name);
}
