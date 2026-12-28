import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/static/",
  build: {
    outDir: "../living_storyworld/web",
    emptyOutDir: true,
    assetsDir: "assets",
    // The app only loads fonts and scripts from its own address.
    assetsInlineLimit: 0,
    license: { fileName: "licenses.md" },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./vitest.setup.ts",
  },
});
