import { describe, expect, it } from "vitest";
import { appendLines, filterLines } from "../src/lib/logs.ts";

describe("lines of the logs on a page", () => {
  it("keep the last lines only, the oldest going first", () => {
    expect(appendLines(["a", "b"], ["c"], 5)).toEqual(["a", "b", "c"]);
    expect(appendLines(["a", "b", "c"], ["d", "e", "f"], 4)).toEqual(["c", "d", "e", "f"]);
    expect(appendLines([], ["a", "b", "c"], 2)).toEqual(["b", "c"]);
  });

  it("filter on a text, whatever its case", () => {
    const lines = ["GET / 200", "GET /missing 404", "Error: connection refused"];
    expect(filterLines(lines, "get")).toEqual(["GET / 200", "GET /missing 404"]);
    expect(filterLines(lines, " error ")).toEqual(["Error: connection refused"]);
    expect(filterLines(lines, "")).toBe(lines);
    expect(filterLines(lines, "timeout")).toEqual([]);
  });
});
