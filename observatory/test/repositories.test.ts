import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createApp } from "../server/app.ts";
import { openActivityStore, type ActivityStore } from "../server/activity.ts";
import { openStore, type Store } from "../server/store.ts";
import { installFakeNebula, installPlan, installResult, repository } from "./fake-nebula.ts";
import { noMetrics } from "./no-metrics.ts";

// The repositories of the organization of the Protos, and the installation of one as a Proto (spec #174): listed and
// planned by the CLI, installed after the review with the password typed again, step by step, each step written in
// Activity by the CLI itself.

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
  directory = mkdtempSync(join(tmpdir(), "observatory-repositories-"));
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

function install(session: Session, body: unknown, path = "/api/repositories/notes/install") {
  return request(path, { method: "POST", session, body });
}

const installCalls = () => fake.calls().filter((call) => call.startsWith("proto install --accept"));

describe("the repositories of the organization", () => {
  it("lists them as the CLI does, with their status", async () => {
    fake.setRepositories([repository(), repository({ name: "Bad_Name", status: "invalid", reason: "rename the repository on GitHub" })]);
    const session = await signIn();
    const response = await request("/api/repositories", { session });
    expect(response.status).toBe(200);
    const listed = (await response.json()) as { organization: string; repositories: { name: string; status: string }[] };
    expect(listed.organization).toBe("my-protos");
    expect(listed.repositories.map(({ name, status }) => [name, status])).toEqual([["notes", "installable"], ["Bad_Name", "invalid"]]);
    expect(fake.calls()).toContain("proto repositories --json");
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("lists those of the connected accounts, with the error of an account alone (ADR 0035)", async () => {
    const accounts = [
      { id: "organization", account: "my-protos", kind: "organization" as const, managed: true, manage_url: null, error: null },
      { id: "3f2a9c1d0e8b", account: "acme", kind: "organization" as const, managed: false, manage_url: "https://github.com/apps/nebula-acme/installations/new", error: "GitHub does not answer" },
    ];
    fake.setRepositories([repository(), repository({ id: 7, name: "shop", account: "acme", connection: "3f2a9c1d0e8b", status: "proto", proto: "boutique" })], accounts);
    const response = await request("/api/repositories", { session: await signIn() });
    expect(response.status).toBe(200);
    const listed = (await response.json()) as { connections: unknown; repositories: { account: string; proto: string | null }[] };
    expect(listed.connections).toEqual(accounts);
    expect(listed.repositories.map(({ account, proto }) => [account, proto])).toEqual([["my-protos", null], ["acme", "boutique"]]);
  });

  it("gives the plan of a repository of a connected account, as the Proto of the name given", async () => {
    const session = await signIn();
    expect((await request("/api/repositories/acme-shop/plan?repository=acme%2Fshop", { session })).status).toBe(200);
    expect(fake.calls()).toContain("proto install --plan --json --repository=acme/shop -- acme-shop");
  });

  it("refuses what names no repository", async () => {
    const session = await signIn();
    for (const wrong of ["shop", "acme/", "acme/a/b", "acme/shop --accept", "-x/y", ""]) {
      expect((await request(`/api/repositories/shop/plan?repository=${encodeURIComponent(wrong)}`, { session })).status).toBe(400);
      expect((await install(session, { password: vector.password, repository: wrong })).status).toBe(400);
    }
    expect((await install(session, { password: vector.password, repository: 3 })).status).toBe(400);
    expect(fake.calls().filter((call) => call.startsWith("proto install"))).toEqual([]);
  });

  it("gives the plan of a repository, read by the CLI", async () => {
    const session = await signIn();
    const response = await request("/api/repositories/notes/plan", { session });
    expect(response.status).toBe(200);
    expect(((await response.json()) as { plan: unknown }).plan).toEqual(installPlan());
    expect(fake.calls()).toContain("proto install --plan --json -- notes");
  });

  it("gives the installation as saved after each step, read on the server alone, writing nothing in Activity (ticket #208)", async () => {
    const session = await signIn();
    const none = await request("/api/repositories/notes/install", { session });
    expect(none.status).toBe(200);
    expect(await none.json()).toEqual({ install: null });
    const running = installResult({ complete: false, steps: installResult().steps.map((step, index) => (index < 3 ? step : { ...step, status: "pending", message: null })) });
    fake.setProgress(running);
    const response = await request("/api/repositories/notes/install", { session });
    expect(((await response.json()) as { install: unknown }).install).toEqual(running);
    expect(fake.calls()).toContain("proto install --progress --json -- notes");
    expect(fake.calls().some((call) => call.startsWith("proto repositories"))).toBe(false);
    expect(activity.list(Date.now())).toEqual([]);
    expect((await request("/api/repositories/notes/install", {})).status).toBe(401);
  });

  it("gives the refusal of the CLI as is", async () => {
    fake.setFailure("the GitHub App reaches no repository my-protos/ghost");
    const session = await signIn();
    const response = await request("/api/repositories/ghost/plan", { session });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toBe("the GitHub App reaches no repository my-protos/ghost");
  });
});

describe("the installation of a repository", () => {
  it("runs the CLI with the selection on its input once the password is typed again, and writes nothing in Activity itself", async () => {
    const session = await signIn();
    const response = await install(session, { password: vector.password, selection: { mcp_servers: ["linear"] } });
    expect(response.status).toBe(200);
    expect(((await response.json()) as { result: unknown }).result).toEqual(installResult());
    expect(installCalls()).toEqual(["proto install --accept --json -- notes"]);
    expect(JSON.parse(fake.installWritten()!)).toEqual({ mcp_servers: ["linear"] });
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("installs a repository of a connected account as the Proto of the name chosen, and takes it up by that name", async () => {
    const session = await signIn();
    const path = "/api/repositories/boutique/install";
    expect((await install(session, { password: vector.password, repository: "acme/shop" }, path)).status).toBe(200);
    expect((await install(session, { password: vector.password, step: "session", repository: "acme/shop" }, `${path}/retry`)).status).toBe(200);
    expect(installCalls()).toEqual(["proto install --accept --json --repository=acme/shop -- boutique", "proto install --accept --json --retry=session -- boutique"]);
    expect((await request(path, { session })).status).toBe(200);
    expect(fake.calls()).toContain("proto install --progress --json -- boutique");
  });

  it("runs one installation at a time on a Proto, writing nothing in Activity for the one refused", async () => {
    const session = await signIn();
    fake.setDelay(1);
    const first = install(session, { password: vector.password, selection: {} });
    await new Promise((resolve) => setTimeout(resolve, 200));
    const second = await install(session, { password: vector.password, selection: {} });
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on notes: wait for it to end." });
    expect((await first).status).toBe(200);
    expect(installCalls()).toEqual(["proto install --accept --json -- notes"]);
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("gives the values of the variables and the MCP tokens on the input of the CLI alone, never in its arguments, the answer or Activity", async () => {
    const secret = "postgres://notes:s3cr3t@db/notes";
    const token = "lin_api_s3cr3t";
    const selection = { mcp_servers: ["linear"], blueprint: true, env: { DATABASE_URL: secret }, mcp_tokens: { NEBULA_MCP_LINEAR: token } };
    const session = await signIn();
    const response = await install(session, { password: vector.password, selection });
    expect(response.status).toBe(200);
    expect(JSON.parse(fake.installWritten()!)).toEqual(selection);
    const seen = [JSON.stringify(fake.calls()), await response.text(), JSON.stringify(activity.list(Date.now()))].join("\n");
    expect(seen).not.toContain(secret);
    expect(seen).not.toContain(token);
  });

  it("gives the values asked again to run a step that takes them", async () => {
    const session = await signIn();
    const selection = { blueprint: true, env: { DATABASE_URL: "again" } };
    const response = await install(session, { password: vector.password, step: "env", selection }, "/api/repositories/notes/install/retry");
    expect(response.status).toBe(200);
    expect(installCalls()).toEqual(["proto install --accept --json --retry=env -- notes"]);
    expect(JSON.parse(fake.installWritten()!)).toEqual(selection);
  });

  it("gives the result step by step when a step failed, and its message", async () => {
    const failed = installResult({
      complete: false,
      steps: installResult().steps.map((step) =>
        step.name === "session" ? { ...step, status: "failed", message: null, error: "could not start the Claude session of notes" } : step,
      ),
    });
    fake.setInstall(failed, "the installation of notes is incomplete: nebula proto install notes --accept --retry session");
    const session = await signIn();
    const response = await install(session, { password: vector.password });
    expect(response.status).toBe(200);
    const answer = (await response.json()) as { result: unknown; error: string };
    expect(answer.result).toEqual(failed);
    expect(answer.error).toContain("--retry session");
    expect(JSON.parse(fake.installWritten()!)).toEqual({});
  });

  it("gives the Pulsars to enable on the input of the CLI, and runs their step again", async () => {
    const session = await signIn();
    const response = await install(session, { password: vector.password, selection: { pulsars: ["nightly"] } });
    expect(response.status).toBe(200);
    expect(JSON.parse(fake.installWritten()!)).toEqual({ pulsars: ["nightly"] });
    const retried = await install(session, { password: vector.password, step: "pulsars", selection: { pulsars: [] } }, "/api/repositories/notes/install/retry");
    expect(retried.status).toBe(200);
    expect(installCalls()).toContain("proto install --accept --json --retry=pulsars -- notes");
    const privileged = await install(session, { password: vector.password, step: "privileged" }, "/api/repositories/notes/install/retry");
    expect(privileged.status).toBe(200);
    expect(installCalls()).toContain("proto install --accept --json --retry=privileged -- notes");
  });

  it("runs a failed step again", async () => {
    const session = await signIn();
    const response = await install(session, { password: vector.password, step: "session" }, "/api/repositories/notes/install/retry");
    expect(response.status).toBe(200);
    expect(installCalls()).toEqual(["proto install --accept --json --retry=session -- notes"]);
  });

  it("refuses a step it does not know, and a selection that is no object", async () => {
    const session = await signIn();
    for (const step of [undefined, "deploy", 3]) {
      const response = await install(session, { password: vector.password, step }, "/api/repositories/notes/install/retry");
      expect(response.status).toBe(400);
    }
    expect((await install(session, { password: vector.password, selection: ["linear"] })).status).toBe(400);
    expect(installCalls()).toEqual([]);
  });

  it("never runs without the password, or with a wrong one", async () => {
    const session = await signIn();
    expect((await install(session, { selection: {} })).status).toBe(400);
    const wrong = await install(session, { password: "not the password" });
    expect(wrong.status).toBe(403);
    expect(((await wrong.json()) as { error: string }).error).toBe("Wrong password.");
    expect((await install(session, { password: "not it", step: "session" }, "/api/repositories/notes/install/retry")).status).toBe(403);
    expect(installCalls()).toEqual([]);
  });

  it("needs a session and its CSRF token", async () => {
    expect((await request("/api/repositories", {})).status).toBe(401);
    const response = await request("/api/repositories/notes/install", { method: "POST", body: { password: vector.password } });
    expect(response.status).toBe(401);
    const session = await signIn();
    expect((await install({ ...session, csrf: "forged" }, { password: vector.password })).status).toBe(403);
    expect(installCalls()).toEqual([]);
  });

  it("gives the refusal of the CLI as is when nothing was installed", async () => {
    fake.setFailure("cannot install my-protos/notes: notes is already a Proto");
    const session = await signIn();
    const response = await install(session, { password: vector.password });
    expect(response.status).toBe(502);
    expect(((await response.json()) as { error: string }).error).toBe("cannot install my-protos/notes: notes is already a Proto");
  });
});

describe("the subdomains and the ceiling of memory of the review (ticket #180)", () => {
  const check = (session: Session, body: unknown) => request("/api/repositories/notes/check", { method: "POST", session, body });

  it("checks them by the CLI as they change, without the password, writing nothing in Activity", async () => {
    const answer = {
      proto: "notes",
      proto_error: "a Proto named 'notes' already exists",
      previews: [{ service: "web", subdomain: "admin", subdomain_error: "'admin' is reserved by Nebula: choose another subdomain" }],
      memory_max_error: "64.0 GiB is more than the memory of the server, 8.0 GiB",
    };
    fake.setCheck(answer);
    const session = await signIn();
    const selection = { previews: [{ service: "web", subdomain: "admin" }], memory_max: "64G" };
    const response = await check(session, { selection });
    expect(response.status).toBe(200);
    expect(((await response.json()) as { check: unknown }).check).toEqual(answer);
    expect(fake.calls()).toContain("proto install --check --json -- notes");
    expect(JSON.parse(fake.checkWritten()!)).toEqual(selection);
    expect(activity.list(Date.now())).toEqual([]);
  });

  it("never gives the CLI a value of the selection to check them", async () => {
    const session = await signIn();
    const selection = { previews: true, memory_max: false, env: { DATABASE_URL: "s3cr3t" }, mcp_tokens: { NEBULA_MCP_LINEAR: "lin_s3cr3t" } };
    expect((await check(session, { selection })).status).toBe(200);
    expect(JSON.parse(fake.checkWritten()!)).toEqual({ previews: true, memory_max: false });
  });

  it("refuses a selection that is no object, and needs a session", async () => {
    const session = await signIn();
    expect((await check(session, { selection: ["web"] })).status).toBe(400);
    expect((await request("/api/repositories/notes/check", { method: "POST", body: { selection: {} } })).status).toBe(401);
    expect(fake.calls().filter((call) => call.startsWith("proto install --check"))).toEqual([]);
  });

  it("gives the Previews and the ceiling of the selection to the installation", async () => {
    const session = await signIn();
    const selection = { previews: [{ service: "web", subdomain: "notes-web" }], memory_max: "2G" };
    expect((await install(session, { password: vector.password, selection })).status).toBe(200);
    expect(JSON.parse(fake.installWritten()!)).toEqual(selection);
  });
});
