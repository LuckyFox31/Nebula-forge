import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installFakeNebula } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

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

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-lifecycle-"));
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
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

type Session = { cookie: string; csrf: string };

function request(path: string, init: { method?: string; cookie?: string; csrf?: string; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.cookie) headers.set("Cookie", init.cookie);
  if (init.csrf) headers.set("X-CSRF-Token", init.csrf);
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

/** Creates a Proto as the interface does: POST, with the cookie, the CSRF token and its name. */
function create(session: Session, body: unknown) {
  return request("/api/protos", { method: "POST", ...session, body });
}

/** Deletes a Proto as the interface does, with its name typed again to confirm. */
function remove(session: Session, proto: string, body: unknown) {
  return request(`/api/protos/${proto}/delete`, { method: "POST", ...session, body });
}

async function entries(session: Session) {
  const response = await request("/api/activity", { cookie: session.cookie });
  return ((await response.json()) as { entries: ActivityEntry[] }).entries;
}

describe("creating a Proto", () => {
  it("needs a session and its CSRF token", async () => {
    const session = await signIn();
    expect((await request("/api/protos", { method: "POST", body: { name: "shop" } })).status).toBe(401);
    expect((await request("/api/protos", { method: "POST", cookie: session.cookie, body: { name: "shop" } })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });

  it("runs nebula proto create, which starts its Claude session, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await create(session, { name: "shop" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "create", proto: "shop", service: null, result: "succeeded", error: null },
    });
    // After "--": whatever the name, the CLI reads it as a name, never as an option.
    expect(fake.calls()).toEqual(["proto create -- shop"]);
    expect((await entries(session)).map((entry) => entry.action)).toEqual(["create"]);
  });

  it("passes any name to the CLI, which alone judges it", async () => {
    const session = await signIn();
    expect((await create(session, { name: "--local" })).status).toBe(200);
    expect(fake.calls()).toEqual(["proto create -- --local"]);
  });

  it("gives the message of the CLI as is for an invalid, reserved or taken name, and writes the failure in Activity", async () => {
    const session = await signIn();
    for (const message of [
      "invalid name 'My Shop': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit",
      "'nebula' is reserved by Nebula: choose another name",
      "a Proto named 'shop' already exists in /home/dev/protos",
    ]) {
      fake.setFailure(message);
      const response = await create(session, { name: "x" });
      expect(response.status).toBe(502);
      expect(await response.json()).toMatchObject({
        error: message,
        entry: { action: "create", proto: "x", result: "failed", error: message },
      });
    }
  });

  it("creates it in the connected account given, and warns when the access to its repository is missing", async () => {
    const session = await signIn();
    fake.setCreated({ proto: "shop", account: "acme", repository: "acme/shop", access_error: null });
    const response = await create(session, { name: "shop", account: "acme" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "create", proto: "shop", result: "succeeded" }, warning: null });
    expect(fake.calls()).toEqual(["proto create --json --account=acme -- shop"]);

    const warning = "blog is created, but the GitHub App of acme does not reach its repository acme/blog: grant it on GitHub";
    fake.setCreated({ proto: "blog", account: "acme", repository: "acme/blog", access_error: warning });
    const warned = await create(session, { name: "blog", account: "acme" });
    expect(warned.status).toBe(200);
    expect(await warned.json()).toMatchObject({ entry: { proto: "blog", result: "succeeded", error: null }, warning });
  });

  it("gives the refusal of the CLI of an account as is, and writes it in Activity", async () => {
    const session = await signIn();
    const message = "no Proto can be created in octocat: GitHub lets an App create repositories in an organization only";
    fake.setFailure(message);
    const response = await create(session, { name: "shop", account: "octocat" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, entry: { action: "create", proto: "shop", result: "failed", error: message } });
  });

  it("creates a local Proto, without GitHub, and never with an account too", async () => {
    const session = await signIn();
    expect((await create(session, { name: "shop", local: true })).status).toBe(200);
    expect(fake.calls()).toEqual(["proto create --local -- shop"]);
    expect((await create(session, { name: "shop", local: false })).status).toBe(200);
    expect(fake.calls().at(-1)).toBe("proto create -- shop");
    for (const body of [{ name: "shop", local: true, account: "acme" }, { name: "shop", local: "yes" }]) {
      expect((await create(session, body)).status).toBe(400);
    }
    expect(fake.calls()).toHaveLength(2);
  });

  it("gives as is why a Proto has no repository while the organization of the Protos is not connected (ADR 0038)", async () => {
    const session = await signIn();
    const message =
      "no Proto can have a repository on GitHub yet: the organization of the Protos is not connected yet: its owner connects it from Account, in the Observatory. Until then, create a local Proto (--local)";
    fake.setFailure(message);
    const response = await create(session, { name: "shop" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, entry: { action: "create", proto: "shop", result: "failed", error: message } });
  });

  it("takes the organization of the Protos without an account, and refuses one that is no name", async () => {
    const session = await signIn();
    expect((await create(session, { name: "shop", account: null })).status).toBe(200);
    expect(fake.calls()).toEqual(["proto create -- shop"]);
    for (const account of ["", 3, ["acme"], {}]) {
      expect((await create(session, { name: "shop", account })).status).toBe(400);
    }
    expect(fake.calls()).toHaveLength(1);
  });

  it("refuses a request without a name", async () => {
    const session = await signIn();
    for (const body of [{}, { name: 3 }, { name: "" }, null]) {
      const response = await create(session, body);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the name of the Proto." });
    }
    expect(fake.calls()).toEqual([]);
    expect(await entries(session)).toEqual([]);
  });
});

describe("deleting a Proto", () => {
  it("needs a session and its CSRF token", async () => {
    const session = await signIn();
    const body = { confirm: "shop", volumes: false };
    expect((await request("/api/protos/shop/delete", { method: "POST", body })).status).toBe(401);
    expect((await request("/api/protos/shop/delete", { method: "POST", cookie: session.cookie, body })).status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });

  it("runs nebula proto delete and keeps the volumes, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await remove(session, "shop", { confirm: "shop", volumes: false });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "delete", proto: "shop", service: null, result: "succeeded", error: null },
    });
    expect(fake.calls()).toEqual(["proto delete -- shop"]);
  });

  it("erases the volumes too when they are ticked, and says so in Activity", async () => {
    const session = await signIn();
    const response = await remove(session, "shop", { confirm: "shop", volumes: true });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "delete-with-volumes", proto: "shop" } });
    expect(fake.calls()).toEqual(["proto delete --volumes -- shop"]);
  });

  it("needs the exact name of the Proto", async () => {
    const session = await signIn();
    for (const confirm of ["Shop", "shop ", "sho", "", undefined, 1]) {
      const response = await remove(session, "shop", { confirm, volumes: false });
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Type the name of the Proto, shop, to delete it." });
    }
    expect(fake.calls()).toEqual([]);
    expect(await entries(session)).toEqual([]);
  });

  it("needs to be told whether to erase the volumes", async () => {
    const session = await signIn();
    for (const volumes of [undefined, "true", 1]) {
      expect((await remove(session, "shop", { confirm: "shop", volumes })).status).toBe(400);
    }
    expect(fake.calls()).toEqual([]);
  });

  it("gives the message of the CLI as is when it fails, and writes the failure in Activity", async () => {
    const session = await signIn();
    fake.setFailure("could not remove the containers of shop: Cannot connect to the Docker daemon");
    const response = await remove(session, "shop", { confirm: "shop", volumes: false });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "could not remove the containers of shop: Cannot connect to the Docker daemon",
      entry: { action: "delete", proto: "shop", result: "failed" },
    });
  });

  it("waits for another action on the same Proto to end", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [restart, deletion] = await Promise.all([
      request("/api/protos/shop/restart", { method: "POST", ...session }),
      remove(session, "shop", { confirm: "shop", volumes: false }),
    ]);
    expect(restart.status).toBe(200);
    expect(deletion.status).toBe(409);
    expect(fake.calls()).toEqual(["proto restart --origin=observatory -- shop"]);
  });
});
