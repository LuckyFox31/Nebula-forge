import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, proto } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";
import { PRIVILEGE_VERBS } from "../shared/protos.ts";

// The Privileged Protos (ADR 0030): the owner approves or refuses a request, makes a Proto privileged or revokes it,
// always after typing the password again; a session alone, stolen or opened on a Device left unlocked, is not enough.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-privileged-"));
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

function request(path: string, init: { method?: string; session?: Session; body?: unknown } = {}) {
  const headers = new Headers({ Host: HOST });
  if (init.session) {
    headers.set("Cookie", init.session.cookie);
    headers.set("X-CSRF-Token", init.session.csrf);
  }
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

function act(session: Session, verb: string, body: unknown, name = "shop") {
  return request(`/api/protos/${name}/privileged/${verb}`, { method: "POST", session, body });
}

const privilegedCalls = () => fake.calls().filter((call) => call.startsWith("privileged"));

describe("the Privileged Protos", () => {
  it("lists whether each Proto is privileged, and the request waiting for the owner", async () => {
    const request_ = { reason: "it runs Docker in Docker", origin: "session" as const, at: "2026-10-08T09:00:00Z" };
    fake.setProtos([proto({ privileged: true }), proto({ name: "blog", path: "/home/dev/protos/blog", privileged_request: request_ })]);
    const session = await signIn();
    const { protos } = (await (await request("/api/protos", { session })).json()) as { protos: { name: string; privileged: boolean; privileged_request: unknown }[] };
    expect(protos.map(({ name, privileged, privileged_request }) => ({ name, privileged, privileged_request }))).toEqual([
      { name: "shop", privileged: true, privileged_request: null },
      { name: "blog", privileged: false, privileged_request: request_ },
    ]);
  });

  it.each(PRIVILEGE_VERBS)("%s runs the CLI once the password is typed again, and writes it in Activity", async (verb) => {
    const session = await signIn();
    const response = await act(session, verb, { password: vector.password });
    expect(response.status).toBe(200);
    expect(privilegedCalls()).toEqual([`privileged ${verb} --origin=observatory -- shop`]);
    expect(activity.list(Date.now())).toMatchObject([{ action: `privileged-${verb}`, proto: "shop", origin: "observatory", result: "succeeded" }]);
  });

  it("keeps the reason of the request it approves or refuses in Activity", async () => {
    fake.setProtos([proto({ privileged_request: { reason: "the network of the server", origin: "nursery", at: "2026-10-08T09:00:00Z" } })]);
    const session = await signIn();
    expect((await act(session, "approve", { password: vector.password })).status).toBe(200);
    expect(activity.list(Date.now())[0]).toMatchObject({ action: "privileged-approve", reason: "the network of the server" });
  });

  it.each(PRIVILEGE_VERBS)("%s never runs without the password, or with a wrong one", async (verb) => {
    const session = await signIn();
    for (const body of [undefined, {}, { password: "" }, { password: 42 }]) {
      const response = await act(session, verb, body);
      expect(response.status).toBe(400);
      expect(((await response.json()) as { error: string }).error).toBe("Type the password.");
    }
    const wrong = await act(session, verb, { password: "not the password" });
    expect(wrong.status).toBe(403);
    expect(((await wrong.json()) as { error: string }).error).toBe("Wrong password.");
    expect(privilegedCalls()).toEqual([]);
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("needs a session and its CSRF token, whatever the password", async () => {
    const response = await request("/api/protos/shop/privileged/grant", { method: "POST", body: { password: vector.password } });
    expect(response.status).toBe(401);
    const session = await signIn();
    const forged = await request("/api/protos/shop/privileged/grant", {
      method: "POST",
      session: { ...session, csrf: "forged" },
      body: { password: vector.password },
    });
    expect(forged.status).toBe(403);
    expect(privilegedCalls()).toEqual([]);
  });

  it("counts a wrong password with the failed logins, and stops guessing after a few", async () => {
    const session = await signIn();
    for (let attempt = 0; attempt < 5; attempt += 1) {
      expect((await act(session, "grant", { password: `guess ${attempt}` })).status).toBe(403);
    }
    const blocked = await act(session, "grant", { password: vector.password });
    expect(blocked.status).toBe(429);
    expect(blocked.headers.get("Retry-After")).toBeTruthy();
    expect((await request("/api/login", { method: "POST", body: { password: vector.password } })).status).toBe(429);
    expect(privilegedCalls()).toEqual([]);
  });

  it("gives the refusal of the CLI as is, and writes the failure in Activity", async () => {
    fake.setFailure("there is no request to make shop a Privileged Proto: nebula privileged list");
    const session = await signIn();
    const response = await act(session, "approve", { password: vector.password });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toBe("there is no request to make shop a Privileged Proto: nebula privileged list");
    expect(activity.list(Date.now())).toMatchObject([{ action: "privileged-approve", result: "failed" }]);
  });

  it("knows no other verb", async () => {
    const session = await signIn();
    expect((await act(session, "request", { password: vector.password })).status).toBe(404);
    expect(privilegedCalls()).toEqual([]);
  });
});
