import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, proto } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";
import { events } from "./sse.ts";
import type { CliProto } from "../shared/protos.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const CODE_SERVER = "https://code.example.com";

let directory: string;
let store: Store;
let activity: ActivityStore;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;
let fake: ReturnType<typeof installFakeNebula>;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-protos-"));
  savedEnv = { ...process.env };
  fake = installFakeNebula(directory);
  store = openStore(join(directory, "observatory.db"));
  activity = openActivityStore(join(directory, "activity.db"));
  app = createApp({
    store,
    activity,
    passwordDigest: vector.digest,
    // Every Device comes through Traefik; app.request() has no address of its own.
    remoteAddress: () => "172.18.0.2",
    codeServerUrl: CODE_SERVER,
    metrics: noMetrics,
    protosIntervalMs: 20,
    heartbeatMs: 20,
  });
});

afterEach(() => {
  process.env = savedEnv;
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
});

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

async function signIn() {
  const response = await request("/api/login", { method: "POST", body: { password: vector.password } });
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

describe("list of the Protos", () => {
  it("needs a session", async () => {
    expect((await request("/api/protos")).status).toBe(401);
    expect(fake.calls()).toEqual([]);
  });

  it("reads the state of the Protos from nebula proto list --json", async () => {
    const { cookie } = await signIn();
    const response = await request("/api/protos", { cookie });
    expect(response.status).toBe(200);
    const { protos } = (await response.json()) as { protos: Record<string, unknown>[] };
    expect(protos).toHaveLength(1);
    expect(protos[0]).toMatchObject({
      name: "shop",
      status: "running",
      services: [{ name: "web", state: "running", health: null }],
      previews: [{ service: "web", url: "https://shop.example.com", port: 80 }],
      session: "active",
      github: "https://github.com/my-protos/shop",
    });
    expect(fake.calls()).toEqual(["proto list --json"]);
  });

  it("links each Proto to its own code-server, under its name, opened on its folder", async () => {
    const { cookie } = await signIn();
    fake.setProtos([proto({ code_server: "running" }), proto({ name: "blog", path: "/home/dev/protos/blog" })]);
    const { protos } = (await (await request("/api/protos", { cookie })).json()) as {
      protos: { name: string; codeServerUrl: string; code_server: string }[];
    };
    for (const { name, codeServerUrl } of protos) {
      const url = new URL(codeServerUrl);
      expect(url.origin).toBe(CODE_SERVER);
      expect(url.pathname).toBe(`/${name}/`);
      expect(url.searchParams.get("folder")).toBe(`/home/dev/protos/${name}`);
    }
    // Whether it runs, as the CLI tells; stopped from a CLI too old to tell.
    expect(protos.map((entry) => entry.code_server)).toEqual(["running", "stopped"]);
  });

  it("gives the state of the session of the Nursery", async () => {
    const { cookie } = await signIn();
    fake.setNursery("failed");
    expect(await (await request("/api/protos", { cookie })).json()).toMatchObject({ nursery: { session: "failed" } });
    // A CLI older than the Nursery in its JSON: its state is unknown.
    fake.setNursery(undefined);
    expect(await (await request("/api/protos", { cookie })).json()).toMatchObject({ nursery: { session: "unknown" } });
  });

  it("gives no GitHub link to a Proto without a remote", async () => {
    const { cookie } = await signIn();
    fake.setProtos([proto({ github: null })]);
    const { protos } = (await (await request("/api/protos", { cookie })).json()) as { protos: { github: unknown }[] };
    expect(protos[0]!.github).toBeNull();
  });

  it("gives the access of each Proto to its repository as the CLI tells it, without reading GitHub", async () => {
    const { cookie } = await signIn();
    const github_access = {
      connection: "3f2a9c1d0e8b", account: "acme", repository: "acme/shop", state: "lost", cause: "repository", reason: "out of reach",
      since: "2026-11-23T12:00:01Z", read_at: "2026-11-23T12:00:01Z", error: null, origin_outdated: false,
    } as const;
    fake.setProtos([proto({ github_access }), proto({ name: "blog", github_access: null })]);
    const { protos } = (await (await request("/api/protos", { cookie })).json()) as { protos: { github_access: unknown }[] };
    expect(protos.map((entry) => entry.github_access)).toEqual([github_access, null]);
    expect(fake.calls()).toEqual(["proto list --json"]);
  });

  it("gives the message of the CLI when it fails", async () => {
    const { cookie } = await signIn();
    fake.setFailure("cannot read the settings of nebula in /etc/nebula/nebula.conf");
    const response = await request("/api/protos", { cookie });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({
      error: "cannot read the settings of nebula in /etc/nebula/nebula.conf",
    });
  });
});

describe("live state of the Protos", () => {
  it("needs a session", async () => {
    expect((await request("/api/protos/events")).status).toBe(401);
  });

  it("sends the state of the Protos at once, then each time it changes", async () => {
    const { cookie } = await signIn();
    const response = await request("/api/protos/events", { cookie });
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toContain("text/event-stream");
    const stream = events(response);

    const first = (await stream.next()) as { event: string; data: { protos: CliProto[] } };
    expect(first.event).toBe("protos");
    expect(first.data.protos[0]).toMatchObject({ name: "shop", status: "running" });

    // Several reads without a change send nothing: the next event is the change.
    await sleep(100);
    expect(fake.calls().length).toBeGreaterThan(2);
    fake.setProtos([proto({ status: "stopped", services: [{ name: "web", state: "exited", health: null }] })]);
    const second = (await stream.next()) as { event: string; data: { protos: CliProto[] } };
    expect(second.event).toBe("protos");
    expect(second.data.protos[0]).toMatchObject({ status: "stopped", services: [{ state: "exited" }] });

    // The state of the Nursery is part of it: a change of it is sent too.
    fake.setNursery("inactive");
    const third = (await stream.next()) as { event: string; data: { nursery: { session: string } } };
    expect(third).toMatchObject({ event: "protos", data: { nursery: { session: "inactive" } } });
    await stream.close();
  });

  it("tells when the CLI fails, and sends the Protos again once it answers", async () => {
    const { cookie } = await signIn();
    const stream = events(await request("/api/protos/events", { cookie }));
    expect((await stream.next())!.event).toBe("protos");

    fake.setFailure("Docker is not running");
    expect(await stream.next()).toEqual({ event: "failure", data: { error: "Docker is not running" } });

    fake.setFailure("");
    expect((await stream.next())!.event).toBe("protos");
    await stream.close();
  });

  it("sends the current state to every Device that connects", async () => {
    const { cookie } = await signIn();
    const phone = events(await request("/api/protos/events", { cookie }));
    expect((await phone.next())!.event).toBe("protos");
    const mac = events(await request("/api/protos/events", { cookie }));
    expect(await mac.next()).toMatchObject({ event: "protos", data: { protos: [{ name: "shop" }] } });
    await phone.close();
    await mac.close();
  });

  it("stops reading the state once no Device listens", async () => {
    const { cookie } = await signIn();
    const stream = events(await request("/api/protos/events", { cookie }));
    await stream.next();
    await stream.close();
    await sleep(50);
    const calls = fake.calls().length;
    await sleep(100);
    expect(fake.calls().length).toBe(calls);
  });

  it("closes once its session ends, from any Device", async () => {
    const phone = await signIn();
    const mac = await signIn();
    const stream = events(await request("/api/protos/events", { cookie: phone.cookie }));
    await stream.next();
    const response = await request("/api/logout-all", { method: "POST", cookie: mac.cookie, csrf: mac.csrf });
    expect(response.status).toBe(204);
    expect(await stream.next()).toBeNull();
  });
});
