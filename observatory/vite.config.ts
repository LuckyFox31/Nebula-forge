import { cpSync, createReadStream, statSync } from "node:fs";
import { join, normalize, sep } from "node:path";
import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** Where the editor of the Charts finds the fonts of Excalidraw: window.EXCALIDRAW_ASSET_PATH, on the Observatory. */
export const EXCALIDRAW_ASSETS = "/excalidraw/";
const EXCALIDRAW_FONTS = fileURLToPath(new URL("./node_modules/@excalidraw/excalidraw/dist/prod/fonts", import.meta.url));

/**
 * Serves the fonts of Excalidraw from the Observatory itself (ADR 0034): copied into the build, served from the
 * dependencies in the demo mode. Excalidraw would fetch them from esm.sh otherwise.
 */
function excalidrawFonts(): Plugin {
  let outDir = "";
  return {
    name: "nebula-excalidraw-fonts",
    configResolved(config) {
      outDir = config.build.outDir;
    },
    configureServer(server) {
      server.middlewares.use(`${EXCALIDRAW_ASSETS}fonts/`, (request, response, next) => {
        const relative = normalize(decodeURIComponent((request.url ?? "").split("?")[0]!)).replace(/^[/\\]+/, "");
        const path = join(EXCALIDRAW_FONTS, relative);
        if (relative.startsWith("..") || !path.startsWith(EXCALIDRAW_FONTS + sep)) return next();
        try {
          if (!statSync(path).isFile()) return next();
        } catch {
          return next();
        }
        response.setHeader("Content-Type", "font/woff2");
        createReadStream(path).pipe(response);
      });
    },
    writeBundle() {
      cpSync(EXCALIDRAW_FONTS, join(outDir, EXCALIDRAW_ASSETS, "fonts"), { recursive: true });
    },
  };
}

// The interface is built into dist/public, which the server serves; the server itself is bundled
// by esbuild into dist/server.mjs (package.json). The tests are those of the server's API.
export default defineConfig({
  plugins: [vue(), tailwindcss(), excalidrawFonts()],
  // vue-i18n in the Composition API only, without its devtools.
  define: {
    __VUE_I18N_FULL_INSTALL__: true,
    __VUE_I18N_LEGACY_API__: false,
    __INTLIFY_PROD_DEVTOOLS__: false,
  },
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    outDir: "dist/public",
    emptyOutDir: true,
  },
  test: {
    include: ["test/**/*.test.ts"],
    environment: "node",
  },
});
