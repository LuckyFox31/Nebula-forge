import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { createHash } from "node:crypto";
import { emptyChart } from "../shared/charts.ts";
import { CHART_CONTENT, chart, chartList, chartSummary, installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The Charts of a Proto (ADR 0034): the routes only call the nebula CLI, which reads and writes the files; a content
// goes to the CLI on its input, and Activity notes a creation and a refused save, never an ordinary one.

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;
const clock = Date.UTC(2026, 9, 4, 12);

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-charts-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    now: () => clock,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

interface Session {
  cookie: string;
  csrf: string;
}

async function signIn(): Promise<Session> {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

function get(path: string, session: Partial<Session>) {
  const headers = new Headers({ Host: HOST });
  if (session.cookie) headers.set("Cookie", session.cookie);
  return app.request(`https://${HOST}/api${path}`, { headers });
}

function post(path: string, session: Partial<Session>, body?: unknown) {
  const headers = new Headers({ Host: HOST });
  if (session.cookie) headers.set("Cookie", session.cookie);
  if (session.csrf) headers.set("X-CSRF-Token", session.csrf);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}/api${path}`, {
    method: "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

function entries(): ActivityEntry[] {
  return activity.list(clock);
}

const DIGEST = chartSummary().sha256;
const sha256 = (text: string) => createHash("sha256").update(text, "utf8").digest("hex");

describe("reading the Charts of a Proto", () => {
  it("lists them and gives one with its content as the CLI reads them, a name never read as an option, and is no action", async () => {
    const session = await signIn();
    const listed = await get("/protos/shop/charts", session);
    expect(listed.status).toBe(200);
    expect(await listed.json()).toEqual({ charts: chartList() });
    const shown = await get("/protos/shop/charts/architecture", session);
    expect(shown.status).toBe(200);
    expect(await shown.json()).toEqual({ chart: chart() });
    expect((await get("/protos/--help/charts", session)).status).toBe(200);
    expect(fake.calls()).toEqual(["chart list --json -- shop", "chart show --json -- shop architecture", "chart list --json -- --help"]);
    expect(entries()).toEqual([]);
  });

  it("refuses an unreadable Chart, with its line, and a bad name without calling the CLI", async () => {
    const session = await signIn();
    const { content: _, ...fields } = chart();
    fake.setChart({ ...fields, status: "unreadable", error: "it holds conflict markers of git", line: 12 }, "…/architecture.excalidraw is unreadable: it holds conflict markers of git (line 12)");
    const response = await get("/protos/shop/charts/architecture", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "…/architecture.excalidraw is unreadable: it holds conflict markers of git (line 12)", unreadable: true, line: 12 });
    expect((await get("/protos/shop/charts/Not_A_Name", session)).status).toBe(400);
    expect(fake.calls()).toEqual(["chart show --json -- shop architecture"]);
    expect(entries()).toEqual([]);
  });

  it("needs a session", async () => {
    expect((await get("/protos/shop/charts", {})).status).toBe(401);
    expect((await get("/protos/shop/charts/architecture", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("creating and saving a Chart", () => {
  it("creates an empty Chart through the CLI, its content on its input, and Activity notes it", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/charts", session, { name: "flow" });
    expect(response.status).toBe(200);
    const body = (await response.json()) as { sha256: string; entry: ActivityEntry };
    expect(body.sha256).toBe(sha256(emptyChart()));
    expect(body.entry).toMatchObject({ action: "chart-create", proto: "shop", chart: "flow", result: "succeeded" });
    expect(fake.calls()).toEqual(["chart write --origin=observatory --expect=none -- shop flow"]);
    expect(fake.chartWritten()).toBe(emptyChart());
    expect(JSON.parse(emptyChart())).toMatchObject({ type: "excalidraw", elements: [] });
    expect(entries()).toHaveLength(1);
    expect(entries()[0]).toMatchObject({ action: "chart-create", proto: "shop", chart: "flow", origin: "observatory" });
    expect((await post("/protos/shop/charts", session, { name: "imported", content: CHART_CONTENT })).status).toBe(200);
    expect(fake.chartWritten()).toBe(CHART_CONTENT);
  });

  it("explains a name taken, and notes the failed creation", async () => {
    const session = await signIn();
    fake.setFailure("shop has a Chart named 'flow' already: choose another name");
    const response = await post("/protos/shop/charts", session, { name: "flow" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: "shop has a Chart named 'flow' already: choose another name" });
    expect(entries()[0]).toMatchObject({ action: "chart-create", chart: "flow", result: "failed" });
  });

  it("saves a Chart read before, its content on the input of the CLI, without any entry of Activity", async () => {
    const session = await signIn();
    const content = CHART_CONTENT.replace("box", "circle");
    const response = await post("/protos/shop/charts/architecture", session, { content, expect: DIGEST });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ sha256: sha256(content) });
    expect(fake.calls()).toEqual([`chart write --origin=observatory --expect=${DIGEST} -- shop architecture`]);
    expect(fake.chartWritten()).toBe(content);
    expect(entries()).toEqual([]);
  });

  it("explains a Chart changed since it was read, or unreadable, and notes the refused save", async () => {
    const session = await signIn();
    fake.setFailure("/home/dev/protos/shop/.nebula/charts/architecture.excalidraw changed since it was read, by the session of shop maybe: read it again", 3);
    const changed = await post("/protos/shop/charts/architecture", session, { content: CHART_CONTENT, expect: DIGEST });
    expect(changed.status).toBe(502);
    const refusal = (await changed.json()) as { entry?: unknown };
    expect(refusal).toMatchObject({ changed: true, error: expect.stringContaining("changed since it was read") });
    // The refused save is in Activity at once, with why: the editor shows it in conflict.
    expect(refusal.entry).toMatchObject({ action: "chart-write", proto: "shop", chart: "architecture", result: "failed", error: expect.stringContaining("changed since it was read") });
    expect(refusal).not.toHaveProperty("unreadable");
    fake.setFailure("/home/dev/protos/shop/.nebula/charts/architecture.excalidraw is unreadable: invalid JSON (line 3)", 8);
    const unreadable = await post("/protos/shop/charts/architecture", session, { content: CHART_CONTENT, expect: DIGEST });
    expect(unreadable.status).toBe(502);
    expect(await unreadable.json()).toMatchObject({ unreadable: true, line: null });
    expect(entries().map((entry) => [entry.action, entry.chart, entry.result])).toEqual([
      ["chart-write", "architecture", "failed"],
      ["chart-write", "architecture", "failed"],
    ]);
  });

  it("explains a Chart above the ceiling, created or saved, and notes the refusal", async () => {
    const session = await signIn();
    const message = "the Chart would weigh 6.2 MiB, above the ceiling of 5.0 MiB of a Chart, its images included (nebula_chart_max_mb): nothing was written; remove or shrink its images";
    fake.setFailure(message, 9);
    const saved = await post("/protos/shop/charts/architecture", session, { content: CHART_CONTENT, expect: DIGEST });
    expect(saved.status).toBe(502);
    expect(await saved.json()).toMatchObject({ tooLarge: true, error: message });
    const created = await post("/protos/shop/charts", session, { name: "heavy", content: CHART_CONTENT });
    expect(created.status).toBe(502);
    expect(await created.json()).toMatchObject({ tooLarge: true, error: message });
    expect(entries().map((entry) => [entry.action, entry.chart, entry.result, entry.error])).toEqual([
      ["chart-create", "heavy", "failed", message],
      ["chart-write", "architecture", "failed", message],
    ]);
  });

  it("refuses a bad name, no content or no SHA-256, without calling the CLI", async () => {
    const session = await signIn();
    for (const [path, body] of [
      ["/protos/shop/charts", { name: "Flow" }],
      ["/protos/shop/charts", { name: "-flow" }],
      ["/protos/shop/charts", { name: "flow", content: 3 }],
      ["/protos/shop/charts", {}],
      ["/protos/shop/charts/a_b", { content: CHART_CONTENT, expect: DIGEST }],
      ["/protos/shop/charts/flow", { expect: DIGEST }],
      ["/protos/shop/charts/flow", { content: CHART_CONTENT }],
      ["/protos/shop/charts/flow", { content: CHART_CONTENT, expect: "none" }],
      ["/protos/shop/charts/flow", { content: CHART_CONTENT, expect: "--force" }],
    ] as const) {
      expect((await post(path, session, body)).status, `${path} ${JSON.stringify(body)}`).toBe(400);
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("needs a session and its CSRF token", async () => {
    expect((await post("/protos/shop/charts", {}, { name: "flow" })).status).toBe(401);
    const session = await signIn();
    expect((await post("/protos/shop/charts", { cookie: session.cookie }, { name: "flow" })).status).toBe(403);
    expect((await post("/protos/shop/charts/architecture", { cookie: session.cookie }, { content: CHART_CONTENT, expect: DIGEST })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });

  it("saves one Chart at a time, apart from the other actions on its Proto", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const first = post("/protos/shop/charts/architecture", session, { content: CHART_CONTENT, expect: DIGEST });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect((await post("/protos/shop/charts/architecture", session, { content: CHART_CONTENT, expect: DIGEST })).status).toBe(409);
    expect((await post("/protos/shop/charts/flow", session, { content: CHART_CONTENT, expect: DIGEST })).status).toBe(200);
    expect((await first).status).toBe(200);
  });
});

describe("renaming and removing a Chart", () => {
  it("renames a Chart read before through the CLI, and Activity notes it with its new name", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/charts/architecture/rename", session, { name: "overview", expect: DIGEST });
    expect(response.status).toBe(200);
    expect(((await response.json()) as { entry: unknown }).entry).toMatchObject({ action: "chart-rename", proto: "shop", chart: "architecture", renamed: "overview", result: "succeeded" });
    expect(fake.calls()).toEqual([`chart rename --origin=observatory --expect=${DIGEST} -- shop architecture overview`]);
    expect(entries()[0]).toMatchObject({ action: "chart-rename", chart: "architecture", renamed: "overview", origin: "observatory" });
  });

  it("removes a Chart read before through the CLI, and Activity notes it", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/charts/architecture/remove", session, { expect: DIGEST });
    expect(response.status).toBe(200);
    expect(fake.calls()).toEqual([`chart remove --origin=observatory --expect=${DIGEST} -- shop architecture`]);
    expect(entries()[0]).toMatchObject({ action: "chart-remove", proto: "shop", chart: "architecture", result: "succeeded" });
    expect(entries()[0]).not.toHaveProperty("renamed");
  });

  it("explains a Chart changed since it was read, or a name taken, and notes the refusal", async () => {
    const session = await signIn();
    fake.setFailure("/home/dev/protos/shop/.nebula/charts/architecture.excalidraw changed since it was read, by the session of shop maybe: read it again", 3);
    const changed = await post("/protos/shop/charts/architecture/remove", session, { expect: DIGEST });
    expect(changed.status).toBe(502);
    expect(await changed.json()).toMatchObject({ changed: true, error: expect.stringContaining("changed since it was read") });
    fake.setFailure("shop has a Chart named 'flow' already: choose another name");
    const taken = await post("/protos/shop/charts/architecture/rename", session, { name: "flow", expect: DIGEST });
    expect(taken.status).toBe(502);
    const body = await taken.json();
    expect(body).toMatchObject({ error: "shop has a Chart named 'flow' already: choose another name" });
    expect(body).not.toHaveProperty("changed");
    expect(entries().map((entry) => [entry.action, entry.chart, entry.renamed, entry.result])).toEqual([
      ["chart-rename", "architecture", "flow", "failed"],
      ["chart-remove", "architecture", undefined, "failed"],
    ]);
  });

  it("refuses a bad name, the same name or no SHA-256, without calling the CLI", async () => {
    const session = await signIn();
    for (const [path, body] of [
      ["/protos/shop/charts/a_b/rename", { name: "flow", expect: DIGEST }],
      ["/protos/shop/charts/architecture/rename", { name: "Flow", expect: DIGEST }],
      ["/protos/shop/charts/architecture/rename", { name: "--force", expect: DIGEST }],
      ["/protos/shop/charts/architecture/rename", { expect: DIGEST }],
      ["/protos/shop/charts/architecture/rename", { name: "architecture", expect: DIGEST }],
      ["/protos/shop/charts/architecture/rename", { name: "flow" }],
      ["/protos/shop/charts/architecture/rename", { name: "flow", expect: "none" }],
      ["/protos/shop/charts/a_b/remove", { expect: DIGEST }],
      ["/protos/shop/charts/architecture/remove", {}],
      ["/protos/shop/charts/architecture/remove", { expect: "--force" }],
    ] as const) {
      expect((await post(path, session, body)).status, `${path} ${JSON.stringify(body)}`).toBe(400);
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("needs a session and its CSRF token", async () => {
    expect((await post("/protos/shop/charts/architecture/remove", {}, { expect: DIGEST })).status).toBe(401);
    const session = await signIn();
    expect((await post("/protos/shop/charts/architecture/remove", { cookie: session.cookie }, { expect: DIGEST })).status).toBe(403);
    expect((await post("/protos/shop/charts/architecture/rename", { cookie: session.cookie }, { name: "flow", expect: DIGEST })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });
});
