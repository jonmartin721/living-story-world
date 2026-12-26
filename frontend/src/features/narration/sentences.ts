/** Finds each sentence in the page. The ones that are not there are undefined. */
export function findSentences(body: Node, sentences: string[]) {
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
  let from = 0;
  return sentences.map((sentence) => {
    const start = text.indexOf(sentence, from);
    if (start < 0) return undefined;
    from = start + sentence.length;
    const range = document.createRange();
    range.setStart(...places[start]);
    const [node, index] = places[from - 1];
    range.setEnd(node, index + 1);
    return range;
  });
}

/** Marks a sentence without changing the page. Older browsers show no mark. */
export function markSentence(range: Range | undefined) {
  if (!("highlights" in CSS)) return;
  if (range) CSS.highlights.set("narration", new Highlight(range));
  else CSS.highlights.delete("narration");
}
