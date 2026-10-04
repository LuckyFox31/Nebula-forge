import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import type { ActivityEntry } from "../shared/activity.ts";
import { installedSkill, installFakeNebula, skillSource } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The Skills (ADR 0021): the routes only call the nebula CLI, which clones, copies and keeps their state.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-skills-"));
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

describe("the global Skills", () => {
  it("are listed as the CLI gives them", async () => {
    const session = await signIn();
    fake.setSkills([installedSkill(), installedSkill({ name: "mine", status: "unmanaged", source: null, commit: null })]);
    const response = await get("/configurations/global/skills", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({
      skills: [installedSkill(), installedSkill({ name: "mine", status: "unmanaged", source: null, commit: null })],
    });
    expect(fake.calls()).toEqual(["skill list --global --json"]);
    // Reading is no action: Activity does not list it.
    expect(entries()).toEqual([]);
  });

  it("need a session", async () => {
    expect((await get("/configurations/global/skills", {})).status).toBe(401);
    expect((await get("/configurations/skills/inspect?address=a/b", {})).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });
});

describe("checking the newer commits of the sources", () => {
  it("happens on demand only, through the CLI, and is no action", async () => {
    const session = await signIn();
    const newer = installedSkill({ latest: "9b1c0d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c", latest_error: null });
    fake.setSkills([newer]);
    const response = await get("/configurations/global/skills?check=1", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ skills: [newer] });
    expect(await get("/configurations/protos/shop/skills?check=1", session)).toHaveProperty("status", 200);
    expect(fake.calls()).toEqual(["skill list --global --check --json", "skill list --proto=shop --check --json"]);
    expect(entries()).toEqual([]);
  });
});

describe("updating Skills", () => {
  it("updates a global Skill through the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/skills/tdd/update", session, {});
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "skill-update", proto: null, skills: ["tdd"], result: "succeeded" } });
    expect(fake.calls()).toEqual(["skill update --global -- tdd"]);
  });

  it("overwrites a Skill modified in place only when forced, written apart in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/skills/tdd/update", session, { force: true });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "skill-overwrite", proto: null, skills: ["tdd"], result: "succeeded" } });
    expect(fake.calls()).toEqual(["skill update --global --force -- tdd"]);
  });

  it("gives the message of the CLI when it refuses a Skill modified in place, and writes the failure in Activity", async () => {
    const session = await signIn();
    const message = "tdd was modified in place since it was installed: updating would lose those changes. Overwrite them with nebula skill update --global --force";
    fake.setFailure(message, 4);
    const response = await post("/configurations/global/skills/tdd/update", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, modified: true, entry: { action: "skill-update", result: "failed", error: message } });
  });

  it("updates every Skill of a source at the level, the source never read as an option", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/skills/update", session, { source: "mattpocock/skills" });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "skill-update", proto: null, source: "mattpocock/skills", result: "succeeded" } });
    expect(await post("/configurations/protos/shop/skills/update", session, { source: "--help", force: true })).toHaveProperty("status", 200);
    expect(fake.calls()).toEqual(["skill update --global --source=mattpocock/skills", "skill update --proto=shop --force --source=--help"]);
    expect(entries()).toMatchObject([{ action: "skill-overwrite", proto: "shop", source: "--help" }, { action: "skill-update", proto: null }]);
  });

  it("refuses a body without a source, or with a force that is no boolean", async () => {
    const session = await signIn();
    for (const body of [undefined, {}, { source: "" }, { source: 3 }, { source: "a/b", force: "yes" }]) {
      const response = await post("/configurations/global/skills/update", session, body);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the source of the Skills to update." });
    }
    const response = await post("/configurations/global/skills/tdd/update", session, { force: 1 });
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ error: "Say whether to overwrite the changes made in place." });
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("updates a Skill of a Proto through the CLI, one at a time with the other actions on the Proto", async () => {
    const session = await signIn();
    fake.setDelay(1);
    const first = post("/configurations/protos/shop/skills/tdd/update", session);
    await new Promise((resolve) => setTimeout(resolve, 200));
    expect((await post("/protos/shop/restart", session)).status).toBe(409);
    expect(await (await first).json()).toMatchObject({ entry: { action: "skill-update", proto: "shop", skills: ["tdd"], result: "succeeded" } });
    expect(fake.calls()).toEqual(["skill update --proto=shop -- tdd"]);
  });

  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    for (const path of ["/configurations/global/skills/tdd/update", "/configurations/global/skills/update", "/configurations/protos/shop/skills/tdd/update", "/configurations/protos/shop/skills/update"]) {
      const body = { source: "a/b" };
      expect((await post(path, {}, body)).status).toBe(401);
      expect((await post(path, { cookie: session.cookie }, body)).status).toBe(403);
    }
    expect(fake.calls()).toEqual([]);
  });
});

describe("inspecting a source", () => {
  it("lists its Skills through the CLI, the address never read as an option", async () => {
    const session = await signIn();
    fake.setSkillSource(skillSource());
    const response = await get(`/configurations/skills/inspect?address=${encodeURIComponent("--help")}`, session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ source: skillSource() });
    expect(fake.calls()).toEqual(["skill inspect --json -- --help"]);
    expect(entries()).toEqual([]);
  });

  it("asks for an address", async () => {
    const session = await signIn();
    for (const query of ["", "?address=", "?address=%20"]) {
      const response = await get(`/configurations/skills/inspect${query}`, session);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the address of a repository of GitHub." });
    }
    expect(fake.calls()).toEqual([]);
  });

  it("gives the message of the CLI when it cannot read the source", async () => {
    const session = await signIn();
    fake.setFailure("cannot read someone/private: it does not exist, or the server cannot read it");
    const response = await get("/configurations/skills/inspect?address=someone/private", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ error: "cannot read someone/private: it does not exist, or the server cannot read it" });
  });
});

describe("installing global Skills", () => {
  it("copies the ticked Skills through the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/skills", session, { address: "mattpocock/skills", skills: ["tdd", "grill", "tdd"] });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "skill-add", proto: null, service: null, skills: ["tdd", "grill"], source: "mattpocock/skills", result: "succeeded", error: null },
    });
    // With "=", a name that starts with a dash stays a value; after "--", the address is never an option.
    expect(fake.calls()).toEqual(["skill add --global --skill=tdd --skill=grill -- mattpocock/skills"]);
    expect(entries()).toMatchObject([{ action: "skill-add", skills: ["tdd", "grill"], source: "mattpocock/skills", result: "succeeded" }]);
  });

  it("refuses a body without an address or a Skill", async () => {
    const session = await signIn();
    for (const body of [undefined, {}, { address: "a/b" }, { address: "a/b", skills: [] }, { address: "", skills: ["tdd"] }, { address: "a/b", skills: [""] }, { address: "a/b", skills: [3] }]) {
      const response = await post("/configurations/global/skills", session, body);
      expect(response.status).toBe(400);
      expect(await response.json()).toEqual({ error: "Give the address of the source and the Skills to install." });
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("gives the message of the CLI when it refuses, and writes the failure in Activity", async () => {
    const session = await signIn();
    fake.setFailure("a global Skill named tdd is already installed: remove it first (nebula skill remove --global tdd)");
    const response = await post("/configurations/global/skills", session, { address: "mattpocock/skills", skills: ["tdd"] });
    expect(response.status).toBe(502);
    const body = (await response.json()) as { error: string; entry: ActivityEntry };
    expect(body.error).toBe("a global Skill named tdd is already installed: remove it first (nebula skill remove --global tdd)");
    expect(body.entry).toMatchObject({ action: "skill-add", result: "failed", error: body.error });
    expect(entries()).toMatchObject([{ action: "skill-add", result: "failed" }]);
  });

  it("runs one change of the global Skills at a time", async () => {
    const session = await signIn();
    fake.setDelay(1);
    const first = post("/configurations/global/skills", session, { address: "mattpocock/skills", skills: ["tdd"] });
    await new Promise((resolve) => setTimeout(resolve, 200));
    const second = await post("/configurations/global/skills/grill/remove", session);
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on the global Skills: wait for it to end." });
    expect((await first).status).toBe(200);
    expect(fake.calls()).toEqual(["skill add --global --skill=tdd -- mattpocock/skills"]);
  });

  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    for (const path of ["/configurations/global/skills", "/configurations/global/skills/tdd/remove"]) {
      const body = { address: "a/b", skills: ["tdd"] };
      expect((await post(path, {}, body)).status).toBe(401);
      expect((await post(path, { cookie: session.cookie }, body)).status).toBe(403);
    }
    expect(fake.calls()).toEqual([]);
  });
});

describe("removing a global Skill", () => {
  it("removes it through the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/global/skills/tdd/remove", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "skill-remove", proto: null, skills: ["tdd"], result: "succeeded" } });
    expect(fake.calls()).toEqual(["skill remove --global -- tdd"]);
  });

  it("gives the message of the CLI when it refuses", async () => {
    const session = await signIn();
    fake.setFailure("no global Skill named 'tdd': see nebula skill list --global");
    const response = await post("/configurations/global/skills/tdd/remove", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: "no global Skill named 'tdd': see nebula skill list --global", entry: { result: "failed" } });
  });
});

describe("the Skills of a Proto", () => {
  const ofShop = (fields: Parameters<typeof installedSkill>[0] = {}) => installedSkill({ level: "proto", proto: "shop", committed: false, ...fields });

  it("are listed as the CLI gives them, the Proto never read as an option", async () => {
    const session = await signIn();
    fake.setSkills([ofShop(), ofShop({ name: "mine", status: "unmanaged", source: null, commit: null, committed: true })]);
    const response = await get("/configurations/protos/shop/skills", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ skills: [ofShop(), ofShop({ name: "mine", status: "unmanaged", source: null, commit: null, committed: true })] });
    expect(await get("/configurations/protos/--help/skills", session)).toHaveProperty("status", 200);
    expect(fake.calls()).toEqual(["skill list --proto=shop --json", "skill list --proto=--help --json"]);
    expect(entries()).toEqual([]);
  });

  it("are installed through the CLI on that Proto alone, and written in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/skills", session, { address: "mattpocock/skills", skills: ["tdd", "grill"] });
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "skill-add", proto: "shop", service: null, skills: ["tdd", "grill"], source: "mattpocock/skills", result: "succeeded" },
    });
    expect(fake.calls()).toEqual(["skill add --proto=shop --skill=tdd --skill=grill -- mattpocock/skills"]);
  });

  it("refuses a body without an address or a Skill", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/skills", session, { address: "mattpocock/skills", skills: [] });
    expect(response.status).toBe(400);
    expect(fake.calls()).toEqual([]);
  });

  it("gives the message of the CLI when a global Skill has the name, and writes the failure in Activity", async () => {
    const session = await signIn();
    const message = "a global Skill named tdd is installed: Claude Code would prefer it, and the one of shop would never be used. Use the global one, or remove it first (nebula skill remove --global tdd)";
    fake.setFailure(message);
    const response = await post("/configurations/protos/shop/skills", session, { address: "mattpocock/skills", skills: ["tdd"] });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({ error: message, entry: { action: "skill-add", proto: "shop", result: "failed", error: message } });
  });

  it("are removed through the CLI, and written in Activity", async () => {
    const session = await signIn();
    const response = await post("/configurations/protos/shop/skills/tdd/remove", session);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ entry: { action: "skill-remove", proto: "shop", skills: ["tdd"], result: "succeeded" } });
    expect(fake.calls()).toEqual(["skill remove --proto=shop -- tdd"]);
  });

  it("change one at a time with the other actions on the Proto, apart from the global Skills", async () => {
    const session = await signIn();
    fake.setDelay(1);
    const first = post("/configurations/protos/shop/skills", session, { address: "mattpocock/skills", skills: ["tdd"] });
    await new Promise((resolve) => setTimeout(resolve, 200));
    const second = await post("/protos/shop/restart", session);
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on shop: wait for it to end." });
    const global = post("/configurations/global/skills/grill/remove", session);
    expect((await first).status).toBe(200);
    expect((await global).status).toBe(200);
  });

  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    expect((await get("/configurations/protos/shop/skills", {})).status).toBe(401);
    for (const path of ["/configurations/protos/shop/skills", "/configurations/protos/shop/skills/tdd/remove"]) {
      const body = { address: "a/b", skills: ["tdd"] };
      expect((await post(path, {}, body)).status).toBe(401);
      expect((await post(path, { cookie: session.cookie }, body)).status).toBe(403);
    }
    expect(fake.calls()).toEqual([]);
  });
});
