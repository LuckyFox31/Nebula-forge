import { describe, expect, it } from "vitest";
import { appendLines, filterLines, logColumns, readLogLine } from "../src/lib/logs.ts";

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

describe("a line of the logs read for the viewer (#204)", () => {
  it("takes the time and the level it starts with, the date dropped", () => {
    expect(readLogLine("2026-10-24T21:41:02.123Z INFO  GET / 200 in 41ms")).toEqual({ time: "21:41:02", level: "info", message: "GET / 200 in 41ms" });
    expect(readLogLine("21:41:12 WARN Image is 2.4 MB")).toEqual({ time: "21:41:12", level: "warn", message: "Image is 2.4 MB" });
    expect(readLogLine("[2026-10-24 21:41:31] [error] api did not answer")).toEqual({ time: "21:41:31", level: "error", message: "api did not answer" });
    expect(readLogLine("level=warn msg=slow")).toEqual({ time: null, level: "warn", message: "msg=slow" });
    expect(readLogLine("FATAL: out of memory")).toEqual({ time: null, level: "error", message: "out of memory" });
  });

  it("tells a date and time with its zone in the time zone asked, one without a zone as written", () => {
    expect(readLogLine("2026-10-24T19:41:02Z INFO up", "Europe/Paris").time).toBe("21:41:02");
    expect(readLogLine("2026-10-24T19:41:02+00:00 up", "Europe/Paris").time).toBe("21:41:02");
    expect(readLogLine("2026-10-24 19:41:02 up", "Europe/Paris").time).toBe("19:41:02");
    expect(readLogLine("19:41:02 up", "Europe/Paris").time).toBe("19:41:02");
  });

  it("finds no level in the middle of a message, and keeps a line without time nor level whole", () => {
    expect(readLogLine("compiled with 0 errors")).toEqual({ time: null, level: null, message: "compiled with 0 errors" });
    expect(readLogLine("Errors: none")).toEqual({ time: null, level: null, message: "Errors: none" });
    expect(readLogLine("")).toEqual({ time: null, level: null, message: "" });
  });
});

describe("the columns of the lines in the viewer", () => {
  it("give the whole width to the message when no line has a time nor a level", () => {
    const columns = logColumns(["[Fri Oct  9 16:55:17 2026] PHP Development Server started"].map((line) => readLogLine(line)));
    expect(columns).toEqual({ phone: "minmax(0, 1fr)", wide: "minmax(0, 1fr)", time: false, level: false });
  });

  it("keep a column for the time, and one for the level beyond a phone, as soon as one line has them", () => {
    const columns = logColumns(["plain line", "2026-10-24T10:00:00Z WARN slow"].map((line) => readLogLine(line, "UTC")));
    expect(columns).toEqual({ phone: "62px minmax(0, 1fr)", wide: "76px 52px minmax(0, 1fr)", time: true, level: true });
  });
});
