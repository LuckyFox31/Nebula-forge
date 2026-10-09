import { describe, expect, it } from "vitest";
import { matches, paginate } from "../src/lib/search.ts";

describe("matches", () => {
  it("finds every word of the query in any of the fields, whatever the case and the accents", () => {
    expect(matches(["frontend-design", "Distinctive interfaces", "claude-plugins-official"], "DESIGN official")).toBe(true);
    expect(matches(["déploiement"], "deploiement")).toBe(true);
    expect(matches(["deploiement"], "Déploiement")).toBe(true);
  });

  it("refuses a query of which one word is nowhere", () => {
    expect(matches(["frontend-design", "Distinctive interfaces"], "design backend")).toBe(false);
  });

  it("matches everything with an empty query, and ignores the missing fields", () => {
    expect(matches(["anything"], "   ")).toBe(true);
    expect(matches([null, undefined, "lint"], "lint")).toBe(true);
  });
});

describe("paginate", () => {
  const items = Array.from({ length: 23 }, (_, index) => index);

  it("cuts the list in pages of the given size", () => {
    expect(paginate(items, 1, 10)).toEqual({ items: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], page: 1, pages: 3, total: 23 });
    expect(paginate(items, 3, 10)).toEqual({ items: [20, 21, 22], page: 3, pages: 3, total: 23 });
  });

  it("brings a page out of range back to the nearest one", () => {
    expect(paginate(items, 9, 10).page).toBe(3);
    expect(paginate(items, 0, 10).page).toBe(1);
  });

  it("has one empty page for an empty list", () => {
    expect(paginate([], 2, 10)).toEqual({ items: [], page: 1, pages: 1, total: 0 });
  });
});
