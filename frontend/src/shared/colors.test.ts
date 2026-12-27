import { colors } from "../testing/samples";
import { applyColors, applySavedColors, colorsOf } from "./colors";

const { style } = document.documentElement;
const shown = () =>
  ["--ground", "--field", "--danger"].map((name) =>
    style.getPropertyValue(name),
  );

it.each([
  ["dark", ["#111", "#888", "#ffa08f"]],
  ["light", ["#fff", "#777", "#a3261b"]],
])("sets every color for the %s look", (look, expected) => {
  applyColors(colors, look);
  expect(style.colorScheme).toBe(look);
  expect(shown()).toEqual(expected);
  style.cssText = "";
  applySavedColors();
  expect(shown()).toEqual(expected);
});

it("gives one part of the page colors of its own", () => {
  expect(colorsOf(colors, "light")).toMatchObject({
    colorScheme: "light",
    "--ground": "#fff",
    "--danger": "#a3261b",
  });
});
