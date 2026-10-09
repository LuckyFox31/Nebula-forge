import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, proto } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";
import { memoryAlert, type ProtoMemory } from "../shared/protos.ts";

// The ceiling of memory of a Proto (ADR 0031): listed with what it uses and the processes the kernel killed for going
// beyond it, set Proto by Proto through the CLI, and signalled once reached.

const GIB = 2 ** 30;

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
  directory = mkdtempSync(join(tmpdir(), "observatory-memory-"));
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

function limit(session: Session, body: unknown, name = "shop") {
  return request(`/api/protos/${name}/memory-limit`, { method: "POST", session, body });
}

const limitCalls = () => fake.calls().filter((call) => call.startsWith("proto limit"));

function memory(fields: Partial<ProtoMemory> = {}): ProtoMemory {
  return { limit: 8 * GIB, custom: false, default: 8 * GIB, used: GIB, oom_kills: 0, ...fields };
}

describe("the ceiling of memory of a Proto", () => {
  it("lists the memory of each Proto, and none from an older CLI", async () => {
    fake.setProtos([proto({ memory: memory({ custom: true, limit: 2 * GIB, oom_kills: 3 }) }), proto({ name: "blog", path: "/home/dev/protos/blog" })]);
    const session = await signIn();
    const { protos } = (await (await request("/api/protos", { session })).json()) as { protos: { name: string; memory: ProtoMemory | null }[] };
    expect(protos.map(({ name, memory }) => ({ name, memory }))).toEqual([
      { name: "shop", memory: memory({ custom: true, limit: 2 * GIB, oom_kills: 3 }) },
      { name: "blog", memory: null },
    ]);
  });

  it("sets its own ceiling in bytes through the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await limit(session, { memory: 4 * GIB });
    expect(response.status).toBe(200);
    expect(limitCalls()).toEqual([`proto limit --origin=observatory --memory=${4 * GIB} -- shop`]);
    expect(activity.list(Date.now())).toMatchObject([{ action: "memory-limit", proto: "shop", origin: "observatory", result: "succeeded" }]);
  });

  it("gives the default ceiling back", async () => {
    const session = await signIn();
    expect((await limit(session, { memory: null })).status).toBe(200);
    expect(limitCalls()).toEqual(["proto limit --origin=observatory --default -- shop"]);
  });

  it("refuses what is not a ceiling of 512 MiB at least, without the CLI", async () => {
    const session = await signIn();
    for (const body of [undefined, {}, { memory: "4G" }, { memory: 1.5 }, { memory: 256 * 2 ** 20 }, { memory: -1 }]) {
      const response = await limit(session, body);
      expect(response.status).toBe(400);
    }
    expect(limitCalls()).toEqual([]);
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("gives the refusal of the CLI as is, and writes the failure in Activity", async () => {
    fake.setFailure("64.0 GiB is more than the memory of the server, 16.0 GiB");
    const session = await signIn();
    const response = await limit(session, { memory: 64 * GIB });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toBe("64.0 GiB is more than the memory of the server, 16.0 GiB");
    expect(activity.list(Date.now())).toMatchObject([{ action: "memory-limit", result: "failed" }]);
  });

  it("needs a session and its CSRF token", async () => {
    expect((await request("/api/protos/shop/memory-limit", { method: "POST", body: { memory: 4 * GIB } })).status).toBe(401);
    expect(limitCalls()).toEqual([]);
  });
});

describe("the signal of a Proto at its ceiling", () => {
  it("signals a Proto whose processes the kernel killed, or that uses most of its ceiling", () => {
    expect(memoryAlert(memory({ oom_kills: 1 }))).toBe("killed");
    expect(memoryAlert(memory({ used: 7.5 * GIB }))).toBe("near");
    expect(memoryAlert(memory({ used: 2 * GIB }))).toBeNull();
    expect(memoryAlert(memory({ used: null }))).toBeNull();
    expect(memoryAlert(memory({ limit: null, used: 7.5 * GIB }))).toBeNull();
    expect(memoryAlert(null)).toBeNull();
  });
});
