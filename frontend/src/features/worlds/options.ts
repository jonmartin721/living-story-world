export const styles = [
  "storybook-ink",
  "watercolor-dream",
  "gouache",
  "oil-painting",
  "art-nouveau",
  "linocut",
  "comic-book",
  "noir-sketch",
  "anime",
  "cinematic",
  "pixel-rpg",
  "lowpoly-iso",
];
export const presets = [
  "cozy-adventure",
  "noir-mystery",
  "epic-fantasy",
  "solarpunk-explorer",
  "gothic-horror",
  "space-opera",
  "slice-of-life",
  "cosmic-horror",
  "cyberpunk-noir",
  "whimsical-fairy-tale",
  "post-apocalyptic",
  "historical-intrigue",
];
/** The same scene in each style. */
const samples = import.meta.glob<string>("./styles/*.webp", {
  eager: true,
  import: "default",
});
export const styleSample = (style: string) => samples[`./styles/${style}.webp`];

export const displayName = (value: string) =>
  ({
    "pixel-rpg": "Pixel RPG",
    "lowpoly-iso": "Low-poly isometric",
    "post-apocalyptic": "Post-apocalyptic",
  })[value] ??
  value.charAt(0).toUpperCase() + value.slice(1).replace(/-/g, " ");
