// Shared by the server and the interface: the Charts of a Proto (ADR 0034), drawings of Excalidraw in
// .nebula/charts/<name>.excalidraw of its folder, as nebula chart list --json and show --json give them (their format is
// in nebula chart --help).

/** A Chart of a Proto, as nebula chart list --json gives it. */
export interface ChartSummary {
  name: string;
  /** Its SHA-256, for expect. */
  sha256: string;
  /** In bytes. */
  size: number;
  /** Whether Excalidraw can open it: an unreadable Chart (invalid JSON, conflict markers of git) is neither opened nor written. */
  status: "readable" | "unreadable";
  /** Why it is unreadable; null when readable. */
  error: string | null;
  /** The line of that error when known; null otherwise. */
  line: number | null;
}

/** The Charts of a Proto, as nebula chart list --json gives them. */
export interface ChartList {
  proto: string;
  /** Its .nebula/charts. */
  folder: string;
  charts: ChartSummary[];
}

/** A readable Chart, as nebula chart show --json gives it: its content as the file holds it. */
export interface Chart {
  proto: string;
  name: string;
  path: string;
  sha256: string;
  size: number;
  status: "readable";
  content: string;
}

/** The name of a Chart, as the CLI accepts it: the rules of the name of a Proto, one lowercase DNS label. */
export const CHART_NAME = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;

/** The exit status of nebula chart show and write on an unreadable Chart. */
export const CHART_UNREADABLE_STATUS = 8;

/** The content of a new Chart: an empty drawing, as Excalidraw exports one. */
export function emptyChart(): string {
  return `${JSON.stringify({ type: "excalidraw", version: 2, source: "nebula", elements: [], appState: {}, files: {} }, null, 2)}\n`;
}

/** The route of the Charts of a Proto in the API. */
export function chartsPath(proto: string): string {
  return `/protos/${encodeURIComponent(proto)}/charts`;
}

/** The route of a Chart of a Proto in the API. */
export function chartPath(proto: string, chart: string): string {
  return `${chartsPath(proto)}/${encodeURIComponent(chart)}`;
}
