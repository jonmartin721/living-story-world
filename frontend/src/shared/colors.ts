import type { CSSProperties } from "react";
import type { Palette } from "../api/types";
import { readSaved, save } from "./storage";

const names = [
  "ground",
  "raised",
  "edge",
  "ink",
  "soft",
  "glow",
  "on-glow",
  "field",
];
// For errors and what can't be undone. It is the same in every world.
const danger = { dark: "#ffa08f", light: "#a3261b" };
const savedKey = "storyworld.colors";

type Colors = { mode: "dark" | "light"; colors: string[] };

const choose = (palette: Palette, preference: string): Colors => {
  const mode =
    preference === "dark" || preference === "light"
      ? preference
      : palette.prefers;
  return { mode, colors: palette[mode] };
};

/** The colors of a world for one element and everything in it. */
export function colorsOf(palette: Palette, preference: string) {
  const chosen = choose(palette, preference);
  return {
    colorScheme: chosen.mode,
    ...Object.fromEntries(variablesOf(chosen)),
  } as CSSProperties;
}

const variablesOf = ({ mode, colors }: Colors) => [
  ...colors.map((color, index) => [`--${names[index]}`, color]),
  ["--danger", danger[mode]],
];

function apply(colors: Colors) {
  const { style } = document.documentElement;
  style.colorScheme = colors.mode;
  for (const [name, color] of variablesOf(colors))
    style.setProperty(name, color);
}

export function applyColors(palette: Palette, preference: string) {
  const chosen = choose(palette, preference);
  apply(chosen);
  save(savedKey, chosen);
}

/** The colors from last time, until this time's are known. */
export function applySavedColors() {
  const saved = readSaved<Colors>(
    savedKey,
    (value) => Array.isArray((value as Colors | null)?.colors),
  );
  if (saved) apply(saved);
}
