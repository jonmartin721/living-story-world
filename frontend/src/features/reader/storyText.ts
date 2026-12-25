import type { ChapterSummary } from "../../api/types";

const heading = /^\s*#{1,3} ([^\n]+)\n*/;

function titleOf(text: string) {
  return text
    .match(heading)?.[1]
    .replace(/^Chapter\s+\w+\s*[:.—–-]\s*/i, "")
    .trim();
}

/** A chapter's text without the title, which the reader shows separately. */
export function storyBody(content: string, title: string) {
  const text = content.replace(/^<!--[\s\S]*?-->\s*/m, "");
  return titleOf(text)?.toLowerCase() === title.trim().toLowerCase()
    ? text.replace(heading, "")
    : text;
}

/** A chapter that is still being written, in the shape of a saved one. */
export function draftChapter(number: number, text: string): ChapterSummary {
  return {
    number,
    title: titleOf(text) || `Chapter ${number}`,
    filename: "",
    characters_in_scene: [],
    choices: [],
  };
}
