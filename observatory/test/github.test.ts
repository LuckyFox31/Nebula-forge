import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { opensEveryRepository, sortedPermissions } from "../shared/github.ts";
import { LOCALES, MESSAGES } from "../src/i18n/locales.ts";
import { captureReturn, readReturn } from "../src/lib/github-return.ts";
import { connection, connectionStart, disconnectedAccount, installFakeNebula, organizationConnection } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The GitHub connections (ADR 0035, ticket #225): the owner connects an account once the password is typed again, from a
// page of its own that alone may post to GitHub; what GitHub gives back is worth one return, of the session that started
// it, within the hour.

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const HOUR = 60 * 60 * 1000;
const CODE = "a1b2c3d4e5f60718";
const ACCOUNT = { account: "acme", kind: "organization", level: "contribute", createRepositories: false };

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;
let time: number;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-github-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  time = Date.now();
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    now: () => time,
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: "https://code.example.com",
    metrics: noMetrics,
    githubReturnWaitMs: 2000,
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

type Session = { cookie: string; csrf: string };

function request(path: string, init: { method?: string; session?: Session; body?: unknown; origin?: string } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.session) {
    headers.set("Cookie", init.session.cookie);
    headers.set("X-CSRF-Token", init.session.csrf);
  }
  if (init.origin) headers.set("Origin", init.origin);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

async function signIn(): Promise<Session> {
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

const start = (session: Session, fields: object = {}) =>
  request("/api/github/connections", { method: "POST", session, body: { password: vector.password, ...ACCOUNT, ...fields } });

/** Starts a connection, and gives the state its page sends GitHub. */
async function started(session: Session): Promise<string> {
  const response = await start(session);
  expect(response.status).toBe(200);
  const { page } = (await response.json()) as { page: string };
  const html = await (await request(page, { session })).text();
  return /state=([A-Za-z0-9_-]+)"/.exec(html)![1]!;
}

const comeBack = (session: Session, body: unknown) => request("/api/github/connections/return", { method: "POST", session, body });
const errorOf = async (response: Response) => ((await response.json()) as { error: string }).error;
const calls = (verb: string) => fake.calls().filter((call) => call.startsWith(`github connection ${verb}`));
const journal = () => activity.list(time);

describe("the list of the GitHub connections", () => {
  it("is what the CLI gives, the organization of the Protos included", async () => {
    fake.setConnections([organizationConnection(), connection()]);
    const session = await signIn();
    const response = await request("/api/github/connections", { session });
    expect(await response.json()).toEqual({ connections: [organizationConnection(), connection()] });
    expect(calls("list")).toEqual(["github connection list --json"]);
  });

  it("is read again on GitHub behind a list when its last reading is old, never at each one", async () => {
    const session = await signIn();
    const list = async () => expect((await request("/api/github/connections", { session })).status).toBe(200);
    const refreshed = (count: number) => vi.waitFor(() => expect(calls("refresh")).toHaveLength(count));
    await list();
    await refreshed(1);
    await list();
    time += 5 * 60 * 1000 - 1;
    await list();
    expect((await request("/api/github/connections/refresh", { method: "POST", session })).status).toBe(200);
    await refreshed(2);
    // Asked for in between: the next one is due later.
    time += 5 * 60 * 1000 - 1;
    await list();
    expect(calls("refresh")).toHaveLength(2);
    time += 1;
    await list();
    await refreshed(3);
    expect(journal()).toEqual([]);
  });

  it("keeps the last known state, marked by the CLI, while GitHub is unreachable", async () => {
    const stale = connection({ state: "active", protos: ["shop"], error: "GitHub does not answer" });
    fake.setConnections([stale]);
    const session = await signIn();
    for (const [path, method] of [["/api/github/connections", "GET"], ["/api/github/connections/refresh", "POST"]] as const) {
      expect(await (await request(path, { method, session })).json()).toEqual({ connections: [stale] });
    }
  });

  it("is read again on GitHub when asked, whatever a return of GitHub says", async () => {
    fake.setConnections([connection({ state: "active" })]);
    const session = await signIn();
    const response = await request("/api/github/connections/refresh", { method: "POST", session, body: { installation_id: "1", state: "forged" } });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ connections: [connection({ state: "active" })] });
    expect(fake.calls()).toEqual(["github connection refresh --json"]);
    expect(journal()).toEqual([]);
  });

  it("needs a session", async () => {
    for (const [path, method] of [["/api/github/connections", "GET"], ["/api/github/connections", "POST"], ["/api/github/connections/refresh", "POST"], ["/api/github/connections/return", "POST"]] as const) {
      expect((await request(path, { method, body: method === "POST" ? { password: vector.password, ...ACCOUNT } : undefined })).status).toBe(401);
    }
    expect(fake.calls()).toEqual([]);
  });
});

describe("what is shown of a connection", () => {
  it("points out one open to every repository, never the organization of the Protos", () => {
    const all = { state: "active", repository_selection: "all" } as const;
    expect(opensEveryRepository(connection(all))).toBe(true);
    expect(opensEveryRepository(connection({ ...all, state: "suspended" }))).toBe(true);
    expect(opensEveryRepository(connection({ ...all, state: "missing" }))).toBe(false);
    expect(opensEveryRepository(connection({ ...all, repository_selection: "selected" }))).toBe(false);
    expect(opensEveryRepository({ ...organizationConnection(), ...all })).toBe(false);
  });

  it("gives its permissions in order, those Nebula does not ask for last", () => {
    const permissions = { zeta: "read", metadata: "read", administration: "write", contents: "write" };
    expect(sortedPermissions(connection({ permissions })).map(([name]) => name)).toEqual(["contents", "administration", "metadata", "zeta"]);
    expect(sortedPermissions(connection())).toEqual([]);
  });
});

describe("starting a connection", () => {
  it("runs the CLI with the choices of the owner, once the password is typed again", async () => {
    const session = await signIn();
    const response = await start(session, { account: " acme ", level: "full", createRepositories: true });
    expect(response.status).toBe(200);
    const body = await response.text();
    expect(JSON.parse(body)).toMatchObject({ page: "/github/connect/3f2a9c1d0e8b" });
    expect(body).not.toContain("state");
    expect(calls("start")).toEqual(["github connection start --json --origin=observatory --kind=organization --level=full --create-repositories -- acme"]);
    expect(journal()).toMatchObject([{ action: "connection-start", account: "acme", proto: null, origin: "observatory", result: "succeeded" }]);
  });

  it("connects the organization of the Protos by the same path, which the CLI alone judges (ADR 0038)", async () => {
    const session = await signIn();
    const response = await start(session, { account: "my-protos", level: "full", createRepositories: true, organization: true });
    expect(response.status).toBe(200);
    expect(calls("start")).toEqual(["github connection start --json --origin=observatory --kind=organization --level=full --create-repositories --organization -- my-protos"]);
    expect((await start(session, { organization: "yes" })).status).toBe(400);
    expect((await start(session, { password: "not the password", organization: true })).status).toBe(403);
    expect(calls("start")).toHaveLength(1);
  });

  it("never runs without the password, or with a wrong one", async () => {
    const session = await signIn();
    expect((await start(session, { password: "" })).status).toBe(400);
    expect((await start(session, { password: "not the password" })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });

  it("refuses a form that is not complete", async () => {
    const session = await signIn();
    for (const fields of [{ account: "" }, { account: 1 }, { kind: "enterprise" }, { level: "admin" }, { level: null }, { createRepositories: "yes" }]) {
      expect((await start(session, fields)).status).toBe(400);
    }
    expect(fake.calls()).toEqual([]);
  });

  it("gives the refusal of the CLI as is, in Activity too", async () => {
    fake.setFailure("acme is already connected (3f2a9c1d0e8b)");
    const session = await signIn();
    const response = await start(session);
    expect(response.status).toBe(502);
    expect(await errorOf(response)).toBe("acme is already connected (3f2a9c1d0e8b)");
    expect(journal()).toMatchObject([{ action: "connection-start", account: "acme", result: "failed", error: "acme is already connected (3f2a9c1d0e8b)" }]);
  });

  it("never sends a form anywhere but to GitHub", async () => {
    for (const action of ["https://evil.example/new", "https://github.com.evil.example/new", "javascript:alert(1)"]) {
      fake.setConnectionStart(connectionStart({ action }));
      const session = await signIn();
      expect((await start(session)).status).toBe(500);
      expect((await request("/github/connect/3f2a9c1d0e8b", { session })).status).toBe(303);
    }
  });
});

describe("disconnecting an account", () => {
  const disconnect = (session: Session, body: object = {}, id = "3f2a9c1d0e8b") =>
    request(`/api/github/connections/${id}/disconnect`, { method: "POST", session, body: { password: vector.password, forget: false, ...body } });

  beforeEach(() => {
    fake.setConnections([organizationConnection(), connection({ state: "active", protos: ["shop"] })], [disconnectedAccount()]);
    fake.setConnection({ ...disconnectedAccount({ id: "3f2a9c1d0e8b", account: "acme" }), error: null });
  });

  it("runs the CLI once the password is typed again, and gives where its App is deleted", async () => {
    const session = await signIn();
    const response = await disconnect(session);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ disconnection: { account: "acme", uninstalled: true, delete_url: disconnectedAccount().delete_url } });
    expect(calls("disconnect")).toEqual(["github connection disconnect --json --origin=observatory -- 3f2a9c1d0e8b"]);
    expect(journal()).toMatchObject([{ action: "connection-disconnect", account: "acme", proto: null, origin: "observatory", result: "succeeded" }]);
  });

  it("never runs without the password, a wrong one, a session, or for a connection there is not", async () => {
    const session = await signIn();
    expect((await disconnect(session, { password: "" })).status).toBe(400);
    expect((await disconnect(session, { password: "not the password" })).status).toBe(403);
    expect((await disconnect(session, { forget: "yes" })).status).toBe(400);
    expect((await disconnect(session, {}, "000000000000")).status).toBe(404);
    expect((await disconnect(session, {}, "--forget")).status).toBe(404);
    expect((await request("/api/github/connections/3f2a9c1d0e8b/disconnect", { method: "POST", body: { password: vector.password, forget: true } })).status).toBe(401);
    expect(calls("disconnect")).toEqual([]);
    expect(journal()).toEqual([]);
  });

  it("says when nothing was erased, and forgets only when asked", async () => {
    const session = await signIn();
    // The list is read before the CLI fails: the failure is of the disconnection alone.
    fake.setDisconnectFailure("nothing was erased, the GitHub App of acme could not be uninstalled: HTTP 503", 10);
    const response = await disconnect(session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ notUninstalled: true, error: expect.stringContaining("nothing was erased") });
    expect(journal()).toMatchObject([{ action: "connection-disconnect", account: "acme", result: "failed" }]);
    fake.setDisconnectFailure("the connection of the organization of the Protos is managed by Ansible", 1);
    const other = (await (await disconnect(session)).json()) as object;
    expect(other).not.toHaveProperty("notUninstalled");
    fake.setDisconnectFailure("", 0);
    expect((await disconnect(session, { forget: true })).status).toBe(200);
    expect(calls("disconnect").at(-1)).toBe("github connection disconnect --json --origin=observatory --forget -- 3f2a9c1d0e8b");
    expect(journal()[0]).toMatchObject({ action: "connection-forget", account: "acme", result: "succeeded" });
  });
});

describe("connecting an account again", () => {
  const KEY = "-----BEGIN RSA PRIVATE KEY-----\nMIIEsecret\n-----END RSA PRIVATE KEY-----\n";
  const reconnect = (session: Session, body: object, id = "5d4c3b2a1908") =>
    request(`/api/github/connections/${id}/reconnect`, { method: "POST", session, body: { password: vector.password, ...body } });

  beforeEach(() => {
    fake.setConnections([organizationConnection(), connection({ state: "needs-key" })], [disconnectedAccount()]);
    fake.setConnection(connection({ id: "5d4c3b2a1908", account: "globex", state: "active" }));
  });

  it("gives the new key of its App to the CLI on its input, never in an argument nor in Activity", async () => {
    const session = await signIn();
    const response = await reconnect(session, { key: KEY });
    expect(response.status).toBe(200);
    const text = await response.text();
    expect(JSON.parse(text)).toMatchObject({ connection: { account: "globex", state: "active" } });
    expect(fake.connectionCode()).toBe(KEY);
    expect(calls("reconnect")).toEqual(["github connection reconnect --json --origin=observatory --key -- 5d4c3b2a1908"]);
    expect(journal()).toMatchObject([{ action: "connection-reconnect", account: "globex", result: "succeeded" }]);
    expect(text + fake.calls().join() + JSON.stringify(journal())).not.toContain("MIIEsecret");
  });

  it("starts a new App from the page of its session, as any connection", async () => {
    const session = await signIn();
    const response = await reconnect(session, { level: "read", createRepositories: true }, "3f2a9c1d0e8b");
    expect(response.status).toBe(200);
    const { page } = (await response.json()) as { page: string };
    expect(calls("reconnect")).toEqual(["github connection reconnect --json --origin=observatory --level=read --create-repositories -- 3f2a9c1d0e8b"]);
    const state = /state=([A-Za-z0-9_-]+)"/.exec(await (await request(page, { session })).text())![1]!;
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
    expect(journal()).toMatchObject([{ action: "connection-complete", account: "acme" }, { action: "connection-reconnect", account: "acme" }]);
  });

  it("refuses without the password, a key or choices, or for an account it does not know", async () => {
    const session = await signIn();
    expect((await reconnect(session, { key: KEY, password: "not the password" })).status).toBe(403);
    for (const body of [{}, { key: "" }, { key: 1 }, { key: "x".repeat(10_001) }, { level: "admin", createRepositories: false }, { level: "read" }]) {
      expect((await reconnect(session, body)).status).toBe(400);
    }
    expect((await reconnect(session, { key: KEY }, "000000000000")).status).toBe(404);
    expect(calls("reconnect")).toEqual([]);
  });

  it("never sends its form anywhere but to GitHub", async () => {
    fake.setConnectionStart(connectionStart({ action: "https://evil.example/new" }));
    const session = await signIn();
    expect((await reconnect(session, { level: "read", createRepositories: false })).status).toBe(500);
    expect((await request("/github/connect/3f2a9c1d0e8b", { session })).status).toBe(303);
  });
});

describe("the page that posts to GitHub", () => {
  it("is a form without a script, the only document whose policy allows it", async () => {
    const session = await signIn();
    const state = await started(session);
    const response = await request("/github/connect/3f2a9c1d0e8b?lang=fr&theme=dark", { session });
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Security-Policy")).toBe("default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action https://github.com");
    expect(response.headers.get("Referrer-Policy")).toBe("no-referrer");
    expect(response.headers.get("X-Frame-Options")).toBe("DENY");
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    const html = await response.text();
    expect(html).not.toContain("<script");
    expect(html).toContain('<html lang="fr">');
    expect(html).toContain(`<form method="post" action="https://github.com/organizations/acme/settings/apps/new?state=${state}">`);
    const manifest = /name="manifest" value="([^"]*)"/.exec(html)![1]!.replace(/&#(\d+);/g, (_, number: string) => String.fromCharCode(Number(number)));
    expect(JSON.parse(manifest)).toEqual(connectionStart().manifest);
    // The interface and its API keep their own policy.
    for (const path of ["/api/session", "/account", "/account/github/return?code=x&state=y"]) {
      expect((await request(path, { session })).headers.get("Content-Security-Policy")).toContain("form-action 'self'");
    }
  });

  it("escapes what it shows", async () => {
    fake.setConnectionStart(connectionStart({ account: '<b>"&' }));
    const session = await signIn();
    await started(session);
    const html = await (await request("/github/connect/3f2a9c1d0e8b?lang=__proto__&theme=%22%3E%3Cscript%3E", { session })).text();
    expect(html).not.toContain("<b>");
    expect(html).not.toContain("<script");
    expect(html).toContain('<html lang="en">');
  });

  it("opens for the session that started it alone, for an hour", async () => {
    const session = await signIn();
    await started(session);
    const other = await signIn();
    for (const response of [await request("/github/connect/3f2a9c1d0e8b"), await request("/github/connect/3f2a9c1d0e8b", { session: other }), await request("/github/connect/ffffffffffff", { session })]) {
      expect(response.status).toBe(303);
      expect(response.headers.get("Location")).toBe("/account");
    }
    time += HOUR;
    expect((await request("/github/connect/3f2a9c1d0e8b", { session })).status).toBe(303);
  });

  it("is in the four languages, with the texts of the interface", async () => {
    const session = await signIn();
    await started(session);
    for (const locale of LOCALES) {
      const html = await (await request(`/github/connect/3f2a9c1d0e8b?lang=${locale}`, { session })).text();
      const texts = MESSAGES[locale].github.page;
      expect(html).toContain(`<html lang="${locale}">`);
      expect(html).toContain(texts.title.replace("{account}", "acme"));
      for (const text of [texts.text, texts.create, MESSAGES[locale].github.back.account]) expect(html).toContain(text);
    }
  });
});

describe("the return of GitHub", () => {
  it("gives the code to the CLI on its input, and nowhere else", async () => {
    const session = await signIn();
    const state = await started(session);
    const response = await comeBack(session, { code: CODE, state });
    expect(response.status).toBe(200);
    const body = await response.text();
    expect(JSON.parse(body)).toMatchObject({ connection: connection() });
    expect(calls("complete")).toEqual(["github connection complete --json --origin=observatory -- 3f2a9c1d0e8b"]);
    expect(fake.connectionCode()).toBe(CODE);
    expect(journal()[0]).toMatchObject({ action: "connection-complete", account: "acme", origin: "observatory", result: "succeeded" });
    for (const text of [body, fake.calls().join("\n"), JSON.stringify(journal())]) {
      expect(text).not.toContain(CODE);
      expect(text).not.toContain(state);
    }
    for (const file of ["observatory.db", "observatory.db-wal", "activity.db", "activity.db-wal"]) {
      expect(readFileSync(join(directory, file)).includes(CODE)).toBe(false);
    }
  });

  it("refuses a state that is absent, unknown or malformed, and writes it in Activity", async () => {
    const session = await signIn();
    await started(session);
    const bodies = [{ code: CODE }, { code: CODE, state: "" }, { code: CODE, state: "x".repeat(43) }, { code: CODE, state: 42 }, { code: CODE, state: "a b" }, {}, null];
    for (const body of bodies) {
      const response = await comeBack(session, body);
      expect(response.status).toBe(400);
      expect(await errorOf(response)).toContain("refused");
    }
    expect(calls("complete")).toEqual([]);
    const refused = journal().filter((entry) => entry.action === "connection-complete");
    expect(refused).toHaveLength(bodies.length);
    for (const entry of refused) {
      expect(entry).toMatchObject({ result: "failed" });
      expect(entry.account).toBeUndefined();
    }
    expect(JSON.stringify(refused)).not.toContain(CODE);
  });

  it("refuses a state used already, the first return having failed or not", async () => {
    const session = await signIn();
    const state = await started(session);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(400);
    const second = await started(session);
    fake.setFailure("the App nebula-acme is public");
    expect((await comeBack(session, { code: CODE, state: second })).status).toBe(502);
    fake.setFailure("");
    expect((await comeBack(session, { code: CODE, state: second })).status).toBe(400);
    expect(calls("complete")).toHaveLength(2);
  });

  it("refuses two returns at once with the same state but one", async () => {
    const session = await signIn();
    const state = await started(session);
    fake.setDelay(0.3);
    const statuses = (await Promise.all([comeBack(session, { code: CODE, state }), comeBack(session, { code: CODE, state })])).map((response) => response.status);
    expect(statuses.sort()).toEqual([200, 400]);
    expect(calls("complete")).toHaveLength(1);
  });

  it("waits for the action under way on the connections", async () => {
    const session = await signIn();
    const state = await started(session);
    fake.setConnectionStart(connectionStart({ id: "aaaaaaaaaaaa", account: "other" }));
    fake.setDelay(0.3);
    const other = start(session, { account: "other" });
    await vi.waitFor(() => expect(calls("start")).toHaveLength(2));
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
    expect((await other).status).toBe(200);
    expect(fake.connectionCode()).toBe(CODE);
  });

  it("keeps its state when that action is too long, for the page to try again with its code", async () => {
    app = createApp({ store, activity, passwordDigest: vector.digest, now: () => time, remoteAddress: () => "172.18.0.2", codeServerUrl: "https://code.example.com", metrics: noMetrics, githubReturnWaitMs: 100 });
    const session = await signIn();
    const state = await started(session);
    fake.setConnectionStart(connectionStart({ id: "aaaaaaaaaaaa", account: "other" }));
    fake.setDelay(0.8);
    const other = start(session, { account: "other" });
    await vi.waitFor(() => expect(calls("start")).toHaveLength(2));
    const response = await comeBack(session, { code: CODE, state });
    expect(response.status).toBe(409);
    expect(await errorOf(response)).toContain("already running on the GitHub connections");
    expect(journal()[0]).toMatchObject({ action: "connection-complete", result: "failed", error: expect.stringContaining("already running") as string });
    expect(calls("complete")).toEqual([]);
    await other;
    fake.setDelay(0);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
    expect(JSON.stringify(journal())).not.toContain(CODE);
    for (const file of ["observatory.db", "observatory.db-wal", "activity.db", "activity.db-wal"]) {
      expect(readFileSync(join(directory, file)).includes(CODE)).toBe(false);
    }
  });

  it("refuses a state more than an hour old", async () => {
    const session = await signIn();
    const state = await started(session);
    time += HOUR;
    expect((await comeBack(session, { code: CODE, state })).status).toBe(400);
    const second = await started(session);
    time += HOUR - 1000;
    expect((await comeBack(session, { code: CODE, state: second })).status).toBe(200);
    expect(calls("complete")).toHaveLength(1);
  });

  it("refuses the state of another session, which keeps it", async () => {
    const session = await signIn();
    const state = await started(session);
    const other = await signIn();
    expect((await comeBack(other, { code: CODE, state })).status).toBe(400);
    expect(calls("complete")).toEqual([]);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
  });

  it("refuses a state whose session ended", async () => {
    const session = await signIn();
    const state = await started(session);
    expect((await request("/api/logout", { method: "POST", session })).status).toBe(204);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(401);
    expect((await comeBack(await signIn(), { code: CODE, state })).status).toBe(400);
    expect(calls("complete")).toEqual([]);
  });

  it("refuses a return without a code, the state used up", async () => {
    const session = await signIn();
    for (const code of [undefined, "", "a b", 42]) {
      const state = await started(session);
      expect((await comeBack(session, { code, state })).status).toBe(400);
    }
    expect(calls("complete")).toEqual([]);
    expect(journal()[0]).toMatchObject({ action: "connection-complete", account: "acme", result: "failed" });
  });

  it("needs the CSRF token, and to come from the Observatory", async () => {
    const session = await signIn();
    const state = await started(session);
    expect((await comeBack({ ...session, csrf: "forged" }, { code: CODE, state })).status).toBe(403);
    for (const origin of ["https://github.com", "null"]) {
      expect((await request("/api/github/connections/return", { method: "POST", session, origin, body: { code: CODE, state } })).status).toBe(403);
    }
    expect((await request(`/api/github/connections/return?code=${CODE}&state=${state}`, { session })).status).toBe(404);
    expect(calls("complete")).toEqual([]);
    expect((await comeBack(session, { code: CODE, state })).status).toBe(200);
  });

  it("gives the failure of the CLI as is, on the account it is about", async () => {
    const session = await signIn();
    const state = await started(session);
    fake.setFailure("the App nebula-acme-1a2b3c is public: delete it");
    const response = await comeBack(session, { code: CODE, state });
    expect(response.status).toBe(502);
    expect(await errorOf(response)).toBe("the App nebula-acme-1a2b3c is public: delete it");
    expect(journal()[0]).toMatchObject({ action: "connection-complete", account: "acme", result: "failed" });
  });
});

describe("the address GitHub comes back to", () => {
  it("has its code and its state taken out at once", () => {
    const replaced: unknown[] = [];
    const page = (pathname: string, search: string) => ({
      location: { pathname, search },
      history: { state: { kept: true }, replaceState: (...args: unknown[]) => void replaced.push(args) },
    });
    expect(captureReturn(page("/account/github/return", `?code=${CODE}&state=abc`))).toEqual({ kind: "created", code: CODE, state: "abc" });
    expect(replaced).toEqual([[{ kept: true }, "", "/account/github/return"]]);
    expect(captureReturn(page("/account/github/installed", "?installation_id=1&setup_action=install"))).toEqual({ kind: "installed" });
    expect(replaced[1]).toEqual([{ kept: true }, "", "/account/github/installed"]);
    expect(captureReturn(page("/account", "?code=x"))).toBeNull();
    expect(replaced).toHaveLength(2);
  });

  it("is read without a code too: the server refuses it", () => {
    expect(readReturn("/account/github/return", "")).toBeNull();
    expect(readReturn("/account/github/return", "?code=x")).toEqual({ kind: "created", code: "x", state: "" });
    expect(readReturn("/account/github/installed", "")).toEqual({ kind: "installed" });
  });
});
