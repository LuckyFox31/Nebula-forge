import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openStore, type Store } from "../server/store.ts";
import { noMetrics } from "./no-metrics.ts";
import type { CliProto } from "../shared/protos.ts";

const vector = JSON.parse(readFileSync(new URL("./password-vector.json", import.meta.url), "utf8")) as {
  password: string;
  digest: string;
};

const HOST = "nebula.example.com";
const CODE_SERVER = "https://code.example.com";

// The nebula CLI is replaced by a fake one, first in the PATH: it logs its arguments and prints the
// JSON of FAKE_NEBULA_PROTOS, or fails with the message of FAKE_NEBULA_FAILS, like the real one.
const FAKE_NEBULA = `#!/bin/sh
echo "$*" >> "$FAKE_NEBULA_LOG"
if [ -s "$FAKE_NEBULA_FAILS" ]; then
  echo "nebula: error: $(cat "$FAKE_NEBULA_FAILS")" >&2
  exit 1
fi
cat "$FAKE_NEBULA_PROTOS"
`;

let directory: string;
let store: Store;
let app: ReturnType<typeof createApp>;
let savedEnv: NodeJS.ProcessEnv;

function proto(fields: Partial<CliProto> = {}): CliProto {
  return {
    name: "shop",
    path: "/home/dev/protos/shop",
    status: "running",
    services: [{ name: "web", state: "running", health: null }],
    error: null,
    previews: [{ service: "web", url: "https://shop.example.com", port: 80 }],
    session: "active",
    github: "https://github.com/my-protos/shop",
    ...fields,
  };
}

function setProtos(protos: CliProto[]) {
  writeFileSync(join(directory, "protos.json"), JSON.stringify({ protos }));
}

function setFailure(message: string) {
  writeFileSync(join(directory, "fails"), message);
}

function cliCalls(): string[] {
  return readFileSync(join(directory, "nebula.log"), "utf8").split("\n").filter(Boolean);
}

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-protos-"));
  const bin = join(directory, "bin");
  mkdirSync(bin);
  writeFileSync(join(bin, "nebula"), FAKE_NEBULA);
  chmodSync(join(bin, "nebula"), 0o755);
  writeFileSync(join(directory, "nebula.log"), "");
  writeFileSync(join(directory, "fails"), "");
  setProtos([proto()]);
  savedEnv = { ...process.env };
  process.env.PATH = `${bin}${delimiter}${process.env.PATH}`;
  process.env.FAKE_NEBULA_LOG = join(directory, "nebula.log");
  process.env.FAKE_NEBULA_PROTOS = join(directory, "protos.json");
  process.env.FAKE_NEBULA_FAILS = join(directory, "fails");
  store = openStore(join(directory, "observatory.db"));
  app = createApp({
    store,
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

/** Reads the events of a stream of server-sent events, one at a time; null once it is closed. */
function events(response: Response) {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  return {
    async next(): Promise<{ event: string; data: unknown } | null> {
      for (;;) {
        const end = buffer.indexOf("\n\n");
        if (end >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const fields = block.split("\n").filter((line) => !line.startsWith(":"));
          // A comment alone keeps the connection alive: no event.
          if (fields.length === 0) continue;
          const event = fields.find((line) => line.startsWith("event: "))?.slice(7) ?? "message";
          const data = fields
            .filter((line) => line.startsWith("data: "))
            .map((line) => line.slice(6))
            .join("\n");
          return { event, data: JSON.parse(data) };
        }
        const timeout = new Promise<never>((_, reject) => setTimeout(() => reject(new Error("no event in 2 s")), 2000));
        const { value, done } = await Promise.race([reader.read(), timeout]);
        if (done) return null;
        buffer += decoder.decode(value, { stream: true });
      }
    },
    close: () => reader.cancel(),
  };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

describe("list of the Protos", () => {
  it("needs a session", async () => {
    expect((await request("/api/protos")).status).toBe(401);
    expect(cliCalls()).toEqual([]);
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
    expect(cliCalls()).toEqual(["proto list --json"]);
  });

  it("links to code-server opened on the folder of each Proto", async () => {
    const { cookie } = await signIn();
    setProtos([proto(), proto({ name: "blog", path: "/home/dev/protos/blog" })]);
    const { protos } = (await (await request("/api/protos", { cookie })).json()) as {
      protos: { name: string; codeServerUrl: string }[];
    };
    for (const { name, codeServerUrl } of protos) {
      const url = new URL(codeServerUrl);
      expect(url.origin).toBe(CODE_SERVER);
      expect(url.searchParams.get("folder")).toBe(`/home/dev/protos/${name}`);
    }
  });

  it("gives no GitHub link to a Proto without a remote", async () => {
    const { cookie } = await signIn();
    setProtos([proto({ github: null })]);
    const { protos } = (await (await request("/api/protos", { cookie })).json()) as { protos: { github: unknown }[] };
    expect(protos[0]!.github).toBeNull();
  });

  it("gives the message of the CLI when it fails", async () => {
    const { cookie } = await signIn();
    setFailure("cannot read the settings of nebula in /etc/nebula/nebula.conf");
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
    expect(cliCalls().length).toBeGreaterThan(2);
    setProtos([proto({ status: "stopped", services: [{ name: "web", state: "exited", health: null }] })]);
    const second = (await stream.next()) as { event: string; data: { protos: CliProto[] } };
    expect(second.event).toBe("protos");
    expect(second.data.protos[0]).toMatchObject({ status: "stopped", services: [{ state: "exited" }] });
    await stream.close();
  });

  it("tells when the CLI fails, and sends the Protos again once it answers", async () => {
    const { cookie } = await signIn();
    const stream = events(await request("/api/protos/events", { cookie }));
    expect((await stream.next())!.event).toBe("protos");

    setFailure("Docker is not running");
    expect(await stream.next()).toEqual({ event: "failure", data: { error: "Docker is not running" } });

    setFailure("");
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
    const calls = cliCalls().length;
    await sleep(100);
    expect(cliCalls().length).toBe(calls);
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
