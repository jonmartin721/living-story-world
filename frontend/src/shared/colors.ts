import type { CSSProperties } from "react";
import type { Palette } from "../api/types";
import { readSaved, save } from "./storage";

const names = ["ground", "raised", "edge", "ink", "soft", "glow", "on-glow"];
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
  const { mode, colors } = choose(palette, preference);
  const variables = colors.map((color, index) => [`--${names[index]}`, color]);
  return {
    colorScheme: mode,
    ...Object.fromEntries(variables),
  } as CSSProperties;
}

function apply({ mode, colors }: Colors) {
  const { style } = document.documentElement;
  style.colorScheme = mode;
  colors.forEach((color, index) =>
    style.setProperty(`--${names[index]}`, color),
  );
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
