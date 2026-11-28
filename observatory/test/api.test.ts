import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Context } from "hono";
import { openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { openStore, type Store } from "../server/store.ts";
import { noMetrics } from "./no-metrics.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const CODE_SERVER = "https://code.example.com";
// Every Device reaches the Observatory through Traefik: one address on the network of the services
// of the Devices. Anything that reaches it directly comes from another address (ADR 0017, ADR 0024).
const TRAEFIK = "172.18.0.2";
const DIRECT = "172.18.0.9";
const DAY = 24 * 60 * 60 * 1000;

let directory: string;
let store: Store;
let clock: number;
let app: ReturnType<typeof createApp>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-test-"));
  store = openStore(join(directory, "observatory.db"));
  clock = Date.UTC(2026, 9, 1, 12);
  app = createApp({ store, activity: openActivityStore(":memory:"), passwordDigest: vector.digest, now: () => clock, remoteAddress, codeServerUrl: CODE_SERVER, metrics: noMetrics });
});

// The address of the connection, which app.request() does not have: given by the test.
function remoteAddress(c: Context) {
  return c.req.header("X-Test-Remote-Address") ?? TRAEFIK;
}

afterEach(() => {
  store.close();
  rmSync(directory, { recursive: true, force: true });
});

function request(
  path: string,
  init: { method?: string; cookie?: string; csrf?: string; origin?: string; body?: unknown; from?: string } = {},
) {
  const headers = new Headers({ Host: HOST, "X-Test-Remote-Address": init.from ?? TRAEFIK });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
  if (init.origin) headers.set("Origin", init.origin);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return app.request(`https://${HOST}${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

function login(password = vector.password, from = TRAEFIK) {
  return request("/api/login", { method: "POST", body: { password }, from });
}

/** Logs in and returns what a browser keeps: the cookie, and the CSRF token from the response. */
async function signIn() {
  const response = await login();
  expect(response.status).toBe(200);
  const setCookie = response.headers.get("Set-Cookie") ?? "";
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: setCookie.split(";")[0]!, csrf: csrfToken };
}

describe("login", () => {
  it("opens a session in a cookie that scripts cannot read, sent over HTTPS to this site only, for 7 days", async () => {
    const response = await login();
    expect(response.status).toBe(200);
    const setCookie = response.headers.get("Set-Cookie") ?? "";
    expect(setCookie).toMatch(/^__Host-observatory_session=[A-Za-z0-9_-]{43};/);
    expect(setCookie).toContain("HttpOnly");
    expect(setCookie).toContain("Secure");
    expect(setCookie).toContain("SameSite=Strict");
    expect(setCookie).toContain("Path=/");
    expect(setCookie).toContain(`Max-Age=${7 * 24 * 60 * 60}`);
    const body = (await response.json()) as { csrfToken: string };
    expect(body.csrfToken).toMatch(/^[A-Za-z0-9_-]{43}$/);
  });

  it("refuses a wrong password, without a cookie", async () => {
    const response = await login("wrong password");
    expect(response.status).toBe(401);
    expect(response.headers.get("Set-Cookie")).toBeNull();
    expect(await response.json()).toEqual({ error: "Wrong password." });
  });

  it("refuses a request without a password", async () => {
    expect((await request("/api/login", { method: "POST", body: {} })).status).toBe(400);
    expect((await request("/api/login", { method: "POST" })).status).toBe(400);
  });

  it("stores no session token in clear", async () => {
    const { cookie } = await signIn();
    const token = cookie.split("=")[1]!;
    expect(readFileSync(join(directory, "observatory.db")).includes(token)).toBe(false);
  });
});

describe("limit of login attempts", () => {
  it("refuses every attempt, the right password included, after 5 failures in 15 minutes", async () => {
    for (let attempt = 0; attempt < 5; attempt++) expect((await login("wrong password")).status).toBe(401);
    const refused = await login();
    expect(refused.status).toBe(429);
    expect(refused.headers.get("Set-Cookie")).toBeNull();
    expect(Number(refused.headers.get("Retry-After"))).toBeGreaterThan(0);
    expect(((await refused.json()) as { error: string }).error).toMatch(/^Too many failed attempts/);
  });

  it("counts attempts made at the same time", async () => {
    const answers = await Promise.all(Array.from({ length: 8 }, () => login("wrong password")));
    expect(answers.filter((answer) => answer.status === 429).length).toBe(3);
  });

  it("lets the right password in again once the failures are 15 minutes old", async () => {
    for (let attempt = 0; attempt < 5; attempt++) await login("wrong password");
    clock += 15 * 60 * 1000 + 1;
    expect((await login()).status).toBe(200);
  });

  it("counts the failures of each address apart: a direct client cannot block the Devices behind Traefik", async () => {
    for (let attempt = 0; attempt < 5; attempt++) expect((await login("wrong password", DIRECT)).status).toBe(401);
    expect((await login(vector.password, DIRECT)).status).toBe(429);
    expect((await login()).status).toBe(200);
  });

  it("keeps blocking an address when another one logs in", async () => {
    for (let attempt = 0; attempt < 5; attempt++) await login("wrong password", DIRECT);
    expect((await login()).status).toBe(200);
    expect((await login(vector.password, DIRECT)).status).toBe(429);
  });

  it("forgets the failures after a successful login", async () => {
    for (let attempt = 0; attempt < 4; attempt++) await login("wrong password");
    expect((await login()).status).toBe(200);
    for (let attempt = 0; attempt < 4; attempt++) expect((await login("wrong password")).status).toBe(401);
    expect((await login()).status).toBe(200);
  });
});

describe("session", () => {
  it("is refused without a cookie, or with an unknown one", async () => {
    expect((await request("/api/session")).status).toBe(401);
    expect((await request("/api/session", { cookie: "__Host-observatory_session=unknown" })).status).toBe(401);
  });

  it("gives the CSRF token of the session back, and the time zone of Nebula", async () => {
    app = createApp({ store, activity: openActivityStore(":memory:"), passwordDigest: vector.digest, now: () => clock, remoteAddress, codeServerUrl: CODE_SERVER, metrics: noMetrics, timezone: "Europe/Paris" });
    const { cookie, csrf } = await signIn();
    const response = await request("/api/session", { cookie });
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ csrfToken: csrf, timezone: "Europe/Paris" });
  });

  it("reads the time zone of Nebula from its environment by default", async () => {
    const { cookie } = await signIn();
    const { timezone } = (await (await request("/api/session", { cookie })).json()) as { timezone: string };
    expect(timezone).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
  });

  it("lasts 7 days after the last request, not after the login", async () => {
    const { cookie } = await signIn();
    clock += 6 * DAY;
    const refreshed = await request("/api/session", { cookie });
    expect(refreshed.status).toBe(200);
    expect(refreshed.headers.get("Set-Cookie")).toContain(`Max-Age=${7 * 24 * 60 * 60}`);
    clock += 6 * DAY;
    expect((await request("/api/session", { cookie })).status).toBe(200);
    clock += 7 * DAY + 1;
    expect((await request("/api/session", { cookie })).status).toBe(401);
  });
});

describe("CSRF protection", () => {
  it("refuses a request that changes something without the CSRF token of the session", async () => {
    const { cookie } = await signIn();
    const response = await request("/api/logout", { method: "POST", cookie });
    expect(response.status).toBe(403);
    expect((await request("/api/session", { cookie })).status).toBe(200);
  });

  it("refuses a request that changes something with another CSRF token", async () => {
    const { cookie } = await signIn();
    const other = await signIn();
    expect((await request("/api/logout", { method: "POST", cookie, csrf: other.csrf })).status).toBe(403);
    expect((await request("/api/logout", { method: "POST", cookie, csrf: "x" })).status).toBe(403);
  });

  it("refuses a request that changes something from another site, the login included", async () => {
    const { cookie, csrf } = await signIn();
    const origin = "https://evil.example.net";
    expect((await request("/api/logout", { method: "POST", cookie, csrf, origin })).status).toBe(403);
    expect((await request("/api/login", { method: "POST", origin, body: { password: vector.password } })).status).toBe(403);
  });

  it("accepts the CSRF token of the session, from the site itself", async () => {
    const { cookie, csrf } = await signIn();
    const response = await request("/api/logout", { method: "POST", cookie, csrf, origin: `https://${HOST}` });
    expect(response.status).toBe(204);
  });
});

describe("logout", () => {
  it("ends this session only, and clears its cookie", async () => {
    const mine = await signIn();
    const other = await signIn();
    const response = await request("/api/logout", { method: "POST", cookie: mine.cookie, csrf: mine.csrf });
    expect(response.status).toBe(204);
    expect(response.headers.get("Set-Cookie")).toMatch(/^__Host-observatory_session=;.*Max-Age=0/);
    expect((await request("/api/session", { cookie: mine.cookie })).status).toBe(401);
    expect((await request("/api/session", { cookie: other.cookie })).status).toBe(200);
  });

  it("from every session invalidates the cookie of every other Device", async () => {
    const phone = await signIn();
    const mac = await signIn();
    const response = await request("/api/logout-all", { method: "POST", cookie: mac.cookie, csrf: mac.csrf });
    expect(response.status).toBe(204);
    expect((await request("/api/session", { cookie: phone.cookie })).status).toBe(401);
    expect((await request("/api/session", { cookie: mac.cookie })).status).toBe(401);
  });

  it("from every session needs the CSRF token", async () => {
    const phone = await signIn();
    const mac = await signIn();
    expect((await request("/api/logout-all", { method: "POST", cookie: mac.cookie })).status).toBe(403);
    expect((await request("/api/session", { cookie: phone.cookie })).status).toBe(200);
  });

  it("a new password, at the next start, ends the sessions opened with the old one", async () => {
    // The first start notes the password and keeps the sessions; a start with the same password changes nothing.
    expect(store.endSessionsOfAnotherPassword(vector.digest)).toBe(false);
    const phone = await signIn();
    expect(store.endSessionsOfAnotherPassword(vector.digest)).toBe(false);
    expect((await request("/api/session", { cookie: phone.cookie })).status).toBe(200);
    // sudo nebula configure password observatory wrote another digest, then the Observatory started again.
    expect(store.endSessionsOfAnotherPassword("scrypt$32768$8$1$another$digest")).toBe(true);
    expect((await request("/api/session", { cookie: phone.cookie })).status).toBe(401);
    expect(store.endSessionsOfAnotherPassword("scrypt$32768$8$1$another$digest")).toBe(false);
  });
});

describe("API", () => {
  it("answers an unknown route with a 404 in JSON, once logged in", async () => {
    const { cookie } = await signIn();
    const response = await request("/api/nothing", { cookie });
    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ error: "Not found." });
  });

  it("tells nothing about its routes before the login", async () => {
    expect((await request("/api/nothing")).status).toBe(401);
  });

  it("forbids being framed and sniffed", async () => {
    const response = await request("/api/session");
    expect(response.headers.get("X-Frame-Options")).toBe("DENY");
    expect(response.headers.get("X-Content-Type-Options")).toBe("nosniff");
    expect(response.headers.get("Content-Security-Policy")).toContain("frame-ancestors 'none'");
  });

  it("lets the editor of the Charts reach nothing out of the Observatory (ADR 0034)", async () => {
    const policy = (await request("/api/session")).headers.get("Content-Security-Policy") ?? "";
    const directives = Object.fromEntries(policy.split(";").map((part) => part.trim().split(/\s+/)).map(([name, ...values]) => [name, values]));
    // An image inserted in a Chart is read from a blob: URL; nothing else than the Observatory itself is reached.
    expect(directives["img-src"]).toEqual(["'self'", "data:", "blob:"]);
    for (const name of ["default-src", "script-src", "connect-src"]) expect(directives[name]).toEqual(["'self'"]);
    expect(policy).not.toMatch(/https?:|\*/);
  });
});

describe("interface", () => {
  beforeEach(() => {
    const publicDir = join(directory, "public");
    mkdirSync(join(publicDir, "assets"), { recursive: true });
    writeFileSync(join(publicDir, "index.html"), "<title>Nebula Observatory</title>");
    writeFileSync(join(publicDir, "assets", "index-abc123.js"), "console.log('nebula')");
    app = createApp({ store, activity: openActivityStore(":memory:"), passwordDigest: vector.digest, now: () => clock, remoteAddress, publicDir, codeServerUrl: CODE_SERVER, metrics: noMetrics });
  });

  it("serves the page of the interface for every route of the interface, logged in or not", async () => {
    for (const path of ["/", "/login", "/some/page"]) {
      const response = await request(path);
      expect(response.status).toBe(200);
      expect(await response.text()).toContain("Nebula Observatory");
      expect(response.headers.get("Cache-Control")).toBe("no-cache");
    }
  });

  it("serves the built files, kept by the browser since their name changes with them", async () => {
    const response = await request("/assets/index-abc123.js");
    expect(response.status).toBe(200);
    expect(await response.text()).toContain("nebula");
    expect(response.headers.get("Cache-Control")).toContain("immutable");
  });

  it("still answers the API in JSON", async () => {
    expect((await request("/api/session")).status).toBe(401);
    expect((await request("/api/nothing")).headers.get("Content-Type")).toContain("application/json");
  });
});
