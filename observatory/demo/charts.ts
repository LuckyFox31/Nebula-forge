import { createHash } from "node:crypto";
import { type Chart, CHART_NAME, CHART_TOO_LARGE_STATUS, CHART_UNREADABLE_STATUS, type ChartList, type ChartSummary } from "../shared/charts.ts";
import { DemoError } from "./errors.ts";
import type { DemoState } from "./state.ts";

// The Charts of the Protos of the demo (ADR 0034), as nebula chart lists, shows and writes them: the content of each
// file of .nebula/charts, with the same checks and refusals.

/** The ceiling of the size of a Chart in the demo, in bytes, as nebula_chart_max_mb sets it by default. */
export const DEMO_CHART_MAX_SIZE = 5 * 2 ** 20;

/** The Charts of each Proto that has some: their content by name, as the files hold it. */
export type DemoCharts = Record<string, Record<string, string>>;

/** An element of Excalidraw, with the fields it writes for each. */
function element(id: string, type: string, x: number, y: number, width: number, height: number, fields: Record<string, unknown> = {}) {
  return {
    id,
    type,
    x,
    y,
    width,
    height,
    angle: 0,
    strokeColor: "#1e1e1e",
    backgroundColor: "transparent",
    fillStyle: "solid",
    strokeWidth: 2,
    strokeStyle: "solid",
    roughness: 1,
    opacity: 100,
    groupIds: [],
    frameId: null,
    roundness: type === "rectangle" ? { type: 3 } : null,
    seed: id.length * 7919,
    version: 1,
    versionNonce: id.length * 104729,
    isDeleted: false,
    boundElements: null,
    updated: 1,
    link: null,
    locked: false,
    ...fields,
  };
}

/** A box with its label in it. */
function box(id: string, x: number, y: number, label: string, backgroundColor: string) {
  return [
    element(id, "rectangle", x, y, 180, 80, { backgroundColor, boundElements: [{ type: "text", id: `${id}-label` }] }),
    element(`${id}-label`, "text", x + 10, y + 27, 160, 25, {
      text: label,
      originalText: label,
      fontSize: 20,
      fontFamily: 5,
      textAlign: "center",
      verticalAlign: "middle",
      containerId: id,
      lineHeight: 1.25,
      autoResize: true,
    }),
  ];
}

/** An arrow from one point to another. */
function arrow(id: string, x: number, y: number, dx: number, dy: number) {
  return element(id, "arrow", x, y, Math.abs(dx), Math.abs(dy), {
    points: [
      [0, 0],
      [dx, dy],
    ],
    startArrowhead: null,
    endArrowhead: "arrow",
    lastCommittedPoint: null,
    startBinding: null,
    endBinding: null,
    elbowed: false,
  });
}

/** A file of Excalidraw holding these elements. */
function excalidraw(elements: unknown[]): string {
  return `${JSON.stringify({ type: "excalidraw", version: 2, source: "https://excalidraw.com", elements, appState: { gridSize: 20, viewBackgroundColor: "#ffffff" }, files: {} }, null, 2)}\n`;
}

/** The Charts the demo starts with: the architecture of shop, its checkout flow, and one left unreadable by a merge. */
export function seedCharts(): DemoCharts {
  return {
    shop: {
      architecture: excalidraw([
        ...box("browser", 40, 40, "Browser", "#a5d8ff"),
        ...box("web", 320, 40, "web (Next.js)", "#b2f2bb"),
        ...box("api", 320, 200, "api (Node)", "#ffec99"),
        ...box("db", 600, 200, "db (Postgres)", "#eebefa"),
        arrow("browser-web", 220, 80, 100, 0),
        arrow("web-api", 410, 120, 0, 80),
        arrow("api-db", 500, 240, 100, 0),
      ]),
      checkout: excalidraw([
        ...box("cart", 40, 40, "Cart", "#ffd8a8"),
        ...box("payment", 300, 40, "Payment", "#ffc9c9"),
        ...box("receipt", 560, 40, "Receipt", "#c3fae8"),
        arrow("cart-payment", 220, 80, 80, 0),
        arrow("payment-receipt", 480, 80, 80, 0),
      ]),
      "legacy-flow": '{\n  "type": "excalidraw",\n<<<<<<< HEAD\n  "elements": [],\n=======\n  "elements": [{"id": "old"}],\n>>>>>>> origin/main\n  "appState": {}\n}\n',
    },
  };
}

function digest(content: string): string {
  return createHash("sha256").update(content, "utf8").digest("hex");
}

function folderOf(proto: string): string {
  return `/home/dev/protos/${proto}/.nebula/charts`;
}

/** Why a content is no file of Excalidraw, with its line when known, as the CLI tells it; null when it is one. */
function chartProblem(content: string): { error: string; line: number | null } | null {
  const lines = content.split("\n");
  const marker = lines.findIndex((line) => /^(?:<{7}|={7}|>{7})(?:\s|$)/.test(line));
  if (marker >= 0) return { error: "it holds conflict markers of git: merge its two sides, or keep one", line: marker + 1 };
  let document: unknown;
  try {
    document = JSON.parse(content);
  } catch (error) {
    return { error: `invalid JSON: ${(error as Error).message}`, line: null };
  }
  if (typeof document !== "object" || document === null || (document as { type?: unknown }).type !== "excalidraw") {
    return { error: 'it is no file of Excalidraw: its JSON has no "type": "excalidraw"', line: null };
  }
  const elements = (document as { elements?: unknown }).elements;
  if (elements !== undefined && !Array.isArray(elements)) return { error: 'its "elements" are not a list', line: null };
  return null;
}

function summary(name: string, content: string): ChartSummary {
  const problem = chartProblem(content);
  return {
    name,
    sha256: digest(content),
    size: Buffer.byteLength(content),
    status: problem === null ? "readable" : "unreadable",
    error: problem?.error ?? null,
    line: problem?.line ?? null,
  };
}

function checkName(name: string) {
  if (!CHART_NAME.test(name)) {
    throw new DemoError(`invalid name of Chart '${name}': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit`);
  }
}

/** The Charts of a Proto, as nebula chart list --json prints them, by name. */
export function listCharts(state: DemoState, proto: string): ChartList {
  const charts = state.charts?.[proto] ?? {};
  return {
    proto,
    folder: folderOf(proto),
    max_size: DEMO_CHART_MAX_SIZE,
    charts: Object.keys(charts)
      .sort()
      .map((name) => summary(name, charts[name]!)),
  };
}

/** An unreadable Chart, as nebula chart show --json prints it before it fails with the exit status 8. */
export interface UnreadableChart extends Omit<ChartSummary, "status"> {
  proto: string;
  path: string;
  max_size: number;
  status: "unreadable";
}

/** A Chart, as nebula chart show --json prints it; for an unreadable one, the demo CLI fails after it (unreadableMessage). */
export function showChart(state: DemoState, proto: string, name: string): Chart | UnreadableChart {
  checkName(name);
  const content = state.charts?.[proto]?.[name];
  if (content === undefined) throw new DemoError(`${proto} has no Chart named '${name}': see nebula chart list ${proto}`);
  const { status, ...fields } = summary(name, content);
  const path = `${folderOf(proto)}/${name}.excalidraw`;
  if (status === "unreadable") return { proto, path, ...fields, max_size: DEMO_CHART_MAX_SIZE, status };
  return { proto, path, name, sha256: fields.sha256, size: fields.size, max_size: DEMO_CHART_MAX_SIZE, status, content };
}

/** The message nebula chart show fails with on an unreadable Chart. */
export function unreadableMessage({ path, error, line }: UnreadableChart): string {
  const where = line === null ? "" : ` (line ${line})`;
  return `${path} is unreadable: ${error}${where}. nebula neither opens nor replaces it: repair it in the folder of the Proto, or ask its session`;
}

/** A size in mebibytes, as the CLI tells it. */
function mebibytes(bytes: number): string {
  return `${(bytes / 2 ** 20).toFixed(1)} MiB`;
}

/**
 * Writes a Chart as nebula chart write does: none creates it, refused when its name is taken; status 3 when it changed
 * since it was read; never over an unreadable one (status 8), nor above the ceiling (status 9).
 */
export function writeChart(state: DemoState, proto: string, name: string, expected: string, content: string): string {
  checkName(name);
  const size = Buffer.byteLength(content);
  if (size > DEMO_CHART_MAX_SIZE) {
    throw new DemoError(
      `the Chart would weigh ${mebibytes(size)}, above the ceiling of ${mebibytes(DEMO_CHART_MAX_SIZE)} of a Chart, its images included (nebula_chart_max_mb): nothing was written; remove or shrink its images`,
      CHART_TOO_LARGE_STATUS,
    );
  }
  const problem = chartProblem(content);
  if (problem !== null) throw new DemoError(`the content read on stdin is no Chart: ${problem.error}`);
  state.charts ??= {};
  const charts = (state.charts[proto] ??= {});
  const current = charts[name];
  const path = `${folderOf(proto)}/${name}.excalidraw`;
  if (expected === "none" && current !== undefined) throw new DemoError(`${proto} has a Chart named '${name}' already: choose another name`);
  if ((current === undefined ? "none" : digest(current)) !== expected) {
    throw new DemoError(`${path} changed since it was read, by the session of ${proto} maybe: read it again`, 3);
  }
  if (current !== undefined && chartProblem(current) !== null) {
    throw new DemoError(`${path} is unreadable: nebula neither opens nor replaces it`, CHART_UNREADABLE_STATUS);
  }
  charts[name] = content;
  return `${expected === "none" ? "Created" : "Wrote"} ${path}, not committed\n`;
}

/** The content of an existing Chart, refused as the CLI does when it has none, or when it changed since it was read. */
function existingChart(state: DemoState, proto: string, name: string, expected: string): string {
  checkName(name);
  if (!/^[0-9a-f]{64}$/.test(expected)) throw new DemoError(`--expect ${expected} is no SHA-256: give that of the Chart as read (nebula chart list --json)`);
  const current = state.charts?.[proto]?.[name];
  if (current === undefined) throw new DemoError(`${proto} has no Chart named '${name}': see nebula chart list ${proto}`);
  if (digest(current) !== expected) {
    throw new DemoError(`${folderOf(proto)}/${name}.excalidraw changed since it was read, by the session of ${proto} maybe: read it again`, 3);
  }
  return current;
}

/**
 * Renames a Chart as nebula chart rename does: refused when the new name is taken, never replaced; status 3 when it
 * changed since it was read. An unreadable one is renamed as it is.
 */
export function renameChart(state: DemoState, proto: string, name: string, newName: string, expected: string): string {
  checkName(newName);
  if (newName === name) throw new DemoError(`the Chart '${name}' is named so already: give it another name`);
  const content = existingChart(state, proto, name, expected);
  const charts = state.charts![proto]!;
  if (charts[newName] !== undefined) throw new DemoError(`${proto} has a Chart named '${newName}' already: choose another name`);
  charts[newName] = content;
  delete charts[name];
  return `Renamed ${folderOf(proto)}/${name}.excalidraw to ${folderOf(proto)}/${newName}.excalidraw, not committed\n`;
}

/** Removes a Chart as nebula chart remove does: status 3 when it changed since it was read. */
export function removeChart(state: DemoState, proto: string, name: string, expected: string): string {
  existingChart(state, proto, name, expected);
  delete state.charts![proto]![name];
  return `Removed ${folderOf(proto)}/${name}.excalidraw, not committed: git keeps it in its history if it was committed\n`;
}

/** Forgets the Charts of a deleted Proto: they were files of its folder. */
export function forgetProtoCharts(state: DemoState, proto: string) {
  delete state.charts?.[proto];
}
