import { findSentences } from "./sentences";

it("finds sentences across formatting and line breaks", () => {
  const body = document.createElement("div");
  body.innerHTML =
    "<p>Hollis <em>really</em> ran.\nShe fell.</p>\n<hr>\n<p>She fell. The end.</p>";
  const ranges = findSentences(body, [
    "Hollis really ran.",
    "She fell.",
    "Not on the page.",
    "She fell.",
    "The end.",
  ]);
  expect(ranges.map((range) => range?.toString())).toEqual([
    "Hollis really ran.",
    "She fell.",
    undefined,
    "She fell.",
    "The end.",
  ]);
  expect(ranges[3]!.startContainer).toBe(
    body.querySelectorAll("p")[1].firstChild,
  );
});
