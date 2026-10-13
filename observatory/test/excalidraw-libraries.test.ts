import { readFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";
import { describe, expect, it } from "vitest";

// The online libraries of Excalidraw are out of the Observatory (ADR 0034), but Excalidraw 0.18 has no option to leave
// them out: the editor of the Charts hides them in CSS (excalidraw-island.css). Each selector it hides must still name
// the element of Excalidraw that reaches libraries.excalidraw.com, in the build (production) as in the demo mode
// (development): fails once Excalidraw renamed one, before a Device sees it again.

const css = readFileSync(
  fileURLToPath(new URL("../src/components/charts-editor/excalidraw-island.css", import.meta.url)),
  "utf8",
);
const bundles = ["prod", "dev"].map((build) => ({
  build,
  code: readFileSync(
    fileURLToPath(new URL(`../node_modules/@excalidraw/excalidraw/dist/${build}/index.js`, import.meta.url)),
    "utf8",
  ),
}));

const HIDDEN = [
  {
    what: "the link to browse the online libraries",
    selector: ".nebula-chart-editor .library-menu-browse-button",
    element: /className:\s*"library-menu-browse-button",\s*href:\s*`\$\{[\w$.]*VITE_APP_LIBRARY_URL\}/,
  },
  {
    what: "the item that publishes the library to libraries.excalidraw.com",
    selector: '.nebula-chart-editor [data-testid="lib-dropdown--remove"]',
    element: /"data-testid":\s*"lib-dropdown--remove",\s*children:\s*[\w$]+\("buttons\.publishLibrary"\)/,
  },
];

describe("the online libraries of Excalidraw, hidden in the editor of the Charts", () => {
  it("hides each of them in the stylesheet of the editor", () => {
    const hidden = /([^{}]*)\{\s*display:\s*none\s*!important;\s*\}/.exec(css.replace(/\/\*[\s\S]*?\*\//g, ""));
    const selectors = hidden?.[1]?.split(",").map((selector) => selector.trim()) ?? [];
    expect(selectors.sort()).toEqual(HIDDEN.map(({ selector }) => selector).sort());
  });

  for (const { build, code } of bundles) {
    for (const { what, element } of HIDDEN) {
      it(`still finds ${what} in Excalidraw (${build})`, () => {
        expect(element.test(code)).toBe(true);
      });
    }
  }
});
