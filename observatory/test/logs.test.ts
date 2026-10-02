import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";
import { events } from "./sse.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const LOGS = "/api/protos/shop/services/web/logs/events";

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-logs-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    heartbeatMs: 20,
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(path: string, init: { method?: string; cookie?: string; csrf?: string } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  return app.request(`https://${HOST}${path}`, { method: init.method ?? "GET", headers });
}

async function signIn() {
  const response = await app.request(`https://${HOST}/api/login`, {
    method: "POST",
    headers: { Host: HOST, "Content-Type": "application/json" },
    body: JSON.stringify({ password: vector.password }),
  });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Reads "lines" events until count lines came: the CLI may print them in several parts. */
async function readLines(stream: ReturnType<typeof events>, count: number) {
  const lines: string[] = [];
  while (lines.length < count) {
    const message = await stream.next();
    expect(message?.event).toBe("lines");
    lines.push(...(message!.data as { lines: string[] }).lines);
  }
  return lines;
}

function alive(pid: number) {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

/** Waits for the process of the follow to end: it is stopped, not left running on the server. */
async function expectEnded(pid: number) {
  for (let attempt = 0; attempt < 50 && alive(pid); attempt++) await sleep(20);
  expect(alive(pid)).toBe(false);
}

async function startedPid() {
  for (let attempt = 0; attempt < 50 && fake.logsPid() === null; attempt++) await sleep(20);
  return fake.logsPid()!;
}

describe("live logs of a service", () => {
  it("need a session", async () => {
    expect((await request(LOGS)).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("send the last 500 lines at once, then the new ones as they come", async () => {
    const { cookie } = await signIn();
    fake.addLogs("listening on :80", "GET / 200");
    const response = await request(LOGS, { cookie });
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toContain("text/event-stream");
    const stream = events(response);

    expect(await readLines(stream, 2)).toEqual(["listening on :80", "GET / 200"]);
    // After "--": whatever the names, the CLI reads them as names, never as options.
    expect(fake.calls()).toEqual(["proto logs --tail 500 --follow -- shop web"]);

    fake.addLogs("GET /missing 404", "");
    expect(await readLines(stream, 2)).toEqual(["GET /missing 404", ""]);
    await stream.close();
  });

  it("stop the follow on the server once the page closes", async () => {
    const { cookie } = await signIn();
    fake.addLogs("ready");
    const stream = events(await request(LOGS, { cookie }));
    await readLines(stream, 1);
    const pid = await startedPid();
    expect(alive(pid)).toBe(true);

    await stream.close();
    await expectEnded(pid);
  });

  it("stop the follow once their session ends, from any Device", async () => {
    const phone = await signIn();
    const mac = await signIn();
    fake.addLogs("ready");
    const stream = events(await request(LOGS, { cookie: phone.cookie }));
    await readLines(stream, 1);
    const pid = await startedPid();

    const response = await request("/api/logout-all", { method: "POST", cookie: mac.cookie, csrf: mac.csrf });
    expect(response.status).toBe(204);
    expect(await stream.next()).toBeNull();
    await expectEnded(pid);
  });

  it("give the message of the CLI as is when it fails, then close", async () => {
    const { cookie } = await signIn();
    fake.setFailure("shop has no service 'web': its services are api");
    const stream = events(await request(LOGS, { cookie }));
    expect(await stream.next()).toEqual({
      event: "failure",
      data: { error: "shop has no service 'web': its services are api" },
    });
    expect(await stream.next()).toBeNull();
  });

  it("tell when the logs end, then close", async () => {
    const { cookie } = await signIn();
    fake.endLogs();
    fake.addLogs("bye");
    const stream = events(await request(LOGS, { cookie }));
    expect(await readLines(stream, 1)).toEqual(["bye"]);
    expect(await stream.next()).toEqual({ event: "end", data: {} });
    expect(await stream.next()).toBeNull();
  });

  it("follow each page on its own", async () => {
    const { cookie } = await signIn();
    fake.addLogs("ready");
    const phone = events(await request(LOGS, { cookie }));
    await readLines(phone, 1);
    const first = await startedPid();
    const mac = events(await request("/api/protos/shop/services/db/logs/events", { cookie }));
    await readLines(mac, 1);
    expect(fake.calls()).toEqual([
      "proto logs --tail 500 --follow -- shop web",
      "proto logs --tail 500 --follow -- shop db",
    ]);

    // Closing one page leaves the other one following.
    await phone.close();
    await expectEnded(first);
    fake.addLogs("still here");
    expect(await readLines(mac, 1)).toEqual(["still here"]);
    await mac.close();
  });
});
