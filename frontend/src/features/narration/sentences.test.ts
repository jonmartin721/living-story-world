import { findPassage, findSentences } from "./sentences";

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

it("finds words with straight or curly quotes", () => {
  const body = document.createElement("div");
  body.innerHTML = "<p>\u201cI don\u2019t know,\u201d she said.</p>";
  expect(findPassage(body, "\"I don't know")?.toString()).toBe(
    "\u201cI don\u2019t know",
  );
});

it("finds words with letters that become two in capitals", () => {
  const body = document.createElement("div");
  body.innerHTML = "<p>Gro\u00dfe Augen. Die Stra\u00dfe war leer.</p>";
  expect(findPassage(body, "STRASSE WAR")?.toString()).toBe("Stra\u00dfe war");
  expect(findPassage(body, "stra\u00dfe")?.toString()).toBe("Stra\u00dfe");
  expect(findPassage(body, "die stras")?.toString()).toBe("Die Stra\u00df");
});

it("finds words in upper or lower case and across formatting", () => {
  const body = document.createElement("div");
  body.innerHTML = "<p>The tin <em>of\nBiscuits</em> was open.</p>";
  expect(findPassage(body, "TIN of  biscuits")?.toString()).toBe(
    "tin of\nBiscuits",
  );
  expect(findPassage(body, "tin of tea")).toBeUndefined();
  expect(findPassage(body, " ")).toBeUndefined();
});
