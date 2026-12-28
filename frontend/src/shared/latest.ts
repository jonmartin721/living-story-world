import type { WorldDetail } from "../api/types";

/** The file of the latest chapter on a page. Every chapter and version has one of its own. */
export const latestOf = ({ chapters }: Pick<WorldDetail, "chapters">) =>
  chapters[chapters.length - 1]?.filename ?? "";
