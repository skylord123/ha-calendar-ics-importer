import { resolve } from "node:path";
import { defineConfig } from "vitest/config";

// Builds one self-contained ES module (Lit included) straight into the
// integration, where Home Assistant serves it from
// /ics_importer/ics-importer-card.js.
export default defineConfig({
  build: {
    target: "es2022",
    outDir: resolve(import.meta.dirname, "../custom_components/ics_importer/frontend"),
    // The folder belongs to the integration; only overwrite our own file.
    emptyOutDir: false,
    copyPublicDir: false,
    sourcemap: false,
    lib: {
      entry: resolve(import.meta.dirname, "src/index.ts"),
      formats: ["es"],
      fileName: () => "ics-importer-card.js",
    },
  },
  test: {
    environment: "happy-dom",
    include: ["test/**/*.test.ts"],
  },
});
