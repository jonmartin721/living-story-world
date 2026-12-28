import { expect, it } from "vitest";
import { fold } from "./text";

it.each([
  ["Stra\u00dfe", "STRASSE", true],
  ["Stra\u00dfe", "STRA\u1e9eE", true],
  ["STRA\u1e9eE", "strasse", true],
  ["\u039f\u0394\u039f\u03a3", "\u03bf\u03b4\u03bf\u03c3", true],
  ["Ilg\u0131n", "Ilgin", false],
  ["Ilg\u0131n", "ILGIN", false],
])("compares %s with %s as the server does", (one, other, same) => {
  expect(fold(one) === fold(other)).toBe(same);
});
