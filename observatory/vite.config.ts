import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vitest/config";

// The interface is built into dist/public, which the server serves; the server itself is bundled
// by esbuild into dist/server.mjs (package.json). The tests are those of the server's API.
export default defineConfig({
  plugins: [vue(), tailwindcss()],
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
