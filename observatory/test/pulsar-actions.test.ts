import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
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
const clock = Date.UTC(2026, 9, 3, 12);

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "observatory-pulsar-actions-"));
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
  expect(response.status).toBe(200);
  const { csrfToken } = (await response.json()) as { csrfToken: string };
  return { cookie: (response.headers.get("Set-Cookie") ?? "").split(";")[0]!, csrf: csrfToken };
}

/** A POST as the interface sends it: the cookie and the CSRF token of the session, a JSON body if any. */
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

const SHELL = { name: "nightly", kind: "shell", text: "npm test", schedule: "*-*-* 03:00:00", modify: false, timeout: 30 };
const CLAUDE = {
  name: "audit",
  kind: "claude",
  text: "Audit the dependencies",
  schedule: "Mon *-*-* 09:00:00",
  modify: true,
  timeout: 45,
  model: "haiku",
  max_turns: 20,
};

describe("actions on the Pulsars", () => {
  const routes: [string, unknown][] = [
    ["/protos/shop/pulsars", SHELL],
    ["/protos/shop/pulsars/nightly/edit", SHELL],
    ["/protos/shop/pulsars/nightly/pause", undefined],
    ["/protos/shop/pulsars/nightly/resume", undefined],
    ["/protos/shop/pulsars/nightly/delete", undefined],
    ["/protos/shop/pulsars/nightly/run", undefined],
    ["/pulsars/pause-all", undefined],
    ["/pulsars/resume-all", undefined],
  ];

  it("need a session and its CSRF token", async () => {
    const session = await signIn();
    for (const [path, body] of routes) {
      expect((await post(path, {}, body)).status).toBe(401);
      expect((await post(path, { cookie: session.cookie }, body)).status).toBe(403);
      expect((await post(path, { cookie: session.cookie, csrf: "wrong" }, body)).status).toBe(403);
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  it("refuse a request of another site", async () => {
    const session = await signIn();
    const response = await app.request(`https://${HOST}/api/pulsars/pause-all`, {
      method: "POST",
      headers: { Host: HOST, Origin: "https://evil.example.org", Cookie: session.cookie, "X-CSRF-Token": session.csrf },
    });
    expect(response.status).toBe(403);
    expect(fake.calls()).toEqual([]);
  });
});

describe("creating a Pulsar", () => {
  it("creates a shell Pulsar through the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/pulsars", session, SHELL);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "pulsar-create", proto: "shop", pulsar: "nightly", service: null, result: "succeeded", error: null },
    });
    // With "=", a value that starts with a dash stays a value; after "--", names are never options.
    expect(fake.calls()).toEqual([
      "pulsar create --shell=npm test --schedule=*-*-* 03:00:00 --timeout=30 -- shop nightly",
    ]);
    expect(entries()).toMatchObject([{ action: "pulsar-create", proto: "shop", pulsar: "nightly", result: "succeeded" }]);
  });

  it("creates a claude Pulsar that may modify, its model and its turns included", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/pulsars", session, CLAUDE)).status).toBe(200);
    expect(fake.calls()).toEqual([
      "pulsar create --claude=Audit the dependencies --schedule=Mon *-*-* 09:00:00 --timeout=45 --modify --model=haiku --max-turns=20 -- shop audit",
    ]);
  });

  it("leaves the defaults of the CLI to what is not given", async () => {
    const session = await signIn();
    const { name, kind, text, schedule } = CLAUDE;
    expect((await post("/protos/shop/pulsars", session, { name, kind, text, schedule })).status).toBe(200);
    expect(fake.calls()).toEqual(["pulsar create --claude=Audit the dependencies --schedule=Mon *-*-* 09:00:00 -- shop audit"]);
  });

  it("never gives a model or turns to a shell Pulsar", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/pulsars", session, { ...SHELL, model: "opus", max_turns: 9 })).status).toBe(200);
    expect(fake.calls()).toEqual(["pulsar create --shell=npm test --schedule=*-*-* 03:00:00 --timeout=30 -- shop nightly"]);
  });

  it("refuses a form it cannot pass to the CLI, on its field, without calling it", async () => {
    const session = await signIn();
    const cases: [unknown, string][] = [
      [null, "name"],
      [{ ...SHELL, name: 4 }, "name"],
      [{ ...SHELL, kind: "cron" }, "kind"],
      [{ ...SHELL, text: undefined }, "text"],
      [{ ...SHELL, schedule: undefined }, "schedule"],
      [{ ...SHELL, modify: "yes" }, "modify"],
      [{ ...SHELL, timeout: "ten" }, "timeout"],
      [{ ...SHELL, timeout: 1.5 }, "timeout"],
      [{ ...CLAUDE, max_turns: "many" }, "max_turns"],
      [{ ...CLAUDE, model: 3 }, "model"],
    ];
    for (const [body, field] of cases) {
      const response = await post("/protos/shop/pulsars", session, body);
      expect(response.status, JSON.stringify(body)).toBe(400);
      expect(await response.json()).toMatchObject({ error: expect.any(String), field });
    }
    expect(fake.calls()).toEqual([]);
    expect(entries()).toEqual([]);
  });

  // The messages of the real CLI (roles/nebula_cli/files/nebula), as it prints them.
  const refusals: [string, string, string][] = [
    [
      "nebula: error: invalid Pulsar name 'Night': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit",
      "name",
      "invalid Pulsar name 'Night': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit",
    ],
    [
      "nebula: error: shop already has a Pulsar named 'nightly': see nebula pulsar list shop",
      "name",
      "shop already has a Pulsar named 'nightly': see nebula pulsar list shop",
    ],
    [
      "nebula: error: invalid schedule 'at night': Failed to parse calendar specification 'at night': Invalid argument\nPlease use the OnCalendar= syntax of systemd",
      "schedule",
      "invalid schedule 'at night': Failed to parse calendar specification 'at night': Invalid argument\nPlease use the OnCalendar= syntax of systemd",
    ],
    [
      "nebula: error: the schedule '2020-01-01' never comes again: use the OnCalendar= syntax of systemd",
      "schedule",
      "the schedule '2020-01-01' never comes again: use the OnCalendar= syntax of systemd",
    ],
    ["nebula: error: unknown model 'gpt': use default, opus, sonnet, haiku", "model", "unknown model 'gpt': use default, opus, sonnet, haiku"],
    [
      "nebula: error: a claude Pulsar on haiku cannot modify: the auto mode of Claude Code, which lets a Pulse write unattended, does not run haiku; choose another model, or give it without --modify",
      "model",
      "a claude Pulsar on haiku cannot modify: the auto mode of Claude Code, which lets a Pulse write unattended, does not run haiku; choose another model, or give it without --modify",
    ],
    [
      "nebula: error: --model and --max-turns are only for a claude Pulsar, given --claude <prompt>",
      "model",
      "--model and --max-turns are only for a claude Pulsar, given --claude <prompt>",
    ],
    ["nebula: error: empty command: give the command of the Pulsar with --shell", "text", "empty command: give the command of the Pulsar with --shell"],
    ["nebula: error: empty prompt: give the prompt of the Pulsar with --claude", "text", "empty prompt: give the prompt of the Pulsar with --claude"],
    [
      "nebula: error: shop has no repository on GitHub: a Pulsar that may modify proposes its changes there, as a draft pull request; give it without --modify",
      "modify",
      "shop has no repository on GitHub: a Pulsar that may modify proposes its changes there, as a draft pull request; give it without --modify",
    ],
    // argparse refuses the numbers itself, after its usage.
    [
      "usage: nebula pulsar create [-h] (--shell COMMAND | --claude PROMPT)\nnebula pulsar create: error: argument --timeout: invalid maximum duration '0': use a number of minutes from 1 to 1440",
      "timeout",
      "invalid maximum duration '0': use a number of minutes from 1 to 1440",
    ],
    [
      "usage: nebula pulsar create [-h] (--shell COMMAND | --claude PROMPT)\nnebula pulsar create: error: argument --max-turns: invalid number of turns '0': use a number from 1 to 1000",
      "max_turns",
      "invalid number of turns '0': use a number from 1 to 1000",
    ],
  ];

  it("gives each refusal of the CLI on the field it is about, and writes it in Activity", async () => {
    const session = await signIn();
    for (const [stderr, field, error] of refusals) {
      fake.setRawFailure(stderr);
      const response = await post("/protos/shop/pulsars", session, CLAUDE);
      expect(response.status, stderr).toBe(502);
      expect(await response.json()).toMatchObject({
        error,
        field,
        entry: { action: "pulsar-create", proto: "shop", pulsar: "audit", result: "failed", error },
      });
    }
    expect(entries()).toHaveLength(refusals.length);
  });

  it("gives any other failure of the CLI on no field", async () => {
    const session = await signIn();
    fake.setFailure("no Proto named shop: see nebula proto list");
    const response = await post("/protos/shop/pulsars", session, SHELL);
    expect(response.status).toBe(502);
    const body = (await response.json()) as { error: string; field?: unknown };
    expect(body.error).toBe("no Proto named shop: see nebula proto list");
    expect(body.field).toBeNull();
  });
});

describe("editing a Pulsar", () => {
  it("passes every field of the form to the CLI, and writes it in Activity", async () => {
    const session = await signIn();
    const { name: _, ...fields } = CLAUDE;
    const response = await post("/protos/shop/pulsars/nightly/edit", session, fields);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      entry: { action: "pulsar-edit", proto: "shop", pulsar: "nightly", result: "succeeded" },
    });
    expect(fake.calls()).toEqual([
      "pulsar edit --claude=Audit the dependencies --schedule=Mon *-*-* 09:00:00 --timeout=45 --modify --model=haiku --max-turns=20 -- shop nightly",
    ]);
  });

  it("takes the modifications away with --no-modify", async () => {
    const session = await signIn();
    const { name: _, ...fields } = SHELL;
    expect((await post("/protos/shop/pulsars/nightly/edit", session, fields)).status).toBe(200);
    expect(fake.calls()).toEqual(["pulsar edit --shell=npm test --schedule=*-*-* 03:00:00 --timeout=30 --no-modify -- shop nightly"]);
  });

  it("changes only what is given", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/pulsars/nightly/edit", session, { schedule: "hourly" })).status).toBe(200);
    expect(fake.calls()).toEqual(["pulsar edit --schedule=hourly -- shop nightly"]);
  });

  it("needs the command or the prompt with the kind", async () => {
    const session = await signIn();
    const response = await post("/protos/shop/pulsars/nightly/edit", session, { kind: "claude" });
    expect(response.status).toBe(400);
    expect(await response.json()).toMatchObject({ field: "text" });
    expect(fake.calls()).toEqual([]);
  });

  it("gives a refusal of the CLI on its field", async () => {
    const session = await signIn();
    fake.setFailure("invalid schedule 'soon': Failed to parse calendar specification 'soon'");
    const response = await post("/protos/shop/pulsars/nightly/edit", session, { schedule: "soon" });
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      field: "schedule",
      entry: { action: "pulsar-edit", proto: "shop", pulsar: "nightly", result: "failed" },
    });
  });
});

describe("pausing, resuming, deleting and running a Pulsar", () => {
  it("each goes through the CLI and into Activity", async () => {
    const session = await signIn();
    for (const action of ["pause", "resume", "delete", "run"]) {
      const response = await post(`/protos/shop/pulsars/nightly/${action}`, session);
      expect(response.status).toBe(200);
      expect(await response.json()).toMatchObject({
        entry: { action: `pulsar-${action}`, proto: "shop", pulsar: "nightly", service: null, result: "succeeded" },
      });
    }
    expect(fake.calls()).toEqual([
      "pulsar pause -- shop nightly",
      "pulsar resume -- shop nightly",
      "pulsar delete -- shop nightly",
      "pulsar run -- shop nightly",
    ]);
    expect(entries().map((entry) => entry.action)).toEqual(["pulsar-run", "pulsar-delete", "pulsar-resume", "pulsar-pause"]);
  });

  it("give the message of the CLI as is when it fails", async () => {
    const session = await signIn();
    fake.setFailure("no Pulsar named 'nightly' in shop: see nebula pulsar list");
    const response = await post("/protos/shop/pulsars/nightly/run", session);
    expect(response.status).toBe(502);
    expect(await response.json()).toMatchObject({
      error: "no Pulsar named 'nightly' in shop: see nebula pulsar list",
      entry: { action: "pulsar-run", result: "failed", error: "no Pulsar named 'nightly' in shop: see nebula pulsar list" },
    });
  });

  it("are unknown beyond pause, resume, delete, run and edit", async () => {
    const session = await signIn();
    expect((await post("/protos/shop/pulsars/nightly/start", session)).status).toBe(404);
    expect(fake.calls()).toEqual([]);
  });

  it("run one at a time on a Pulsar, but not on another Pulsar, nor on the containers of the Proto", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [first, second, other, containers] = await Promise.all([
      post("/protos/shop/pulsars/nightly/run", session),
      post("/protos/shop/pulsars/nightly/pause", session),
      post("/protos/shop/pulsars/audit/run", session),
      post("/protos/shop/restart", session),
    ]);
    expect(first.status).toBe(200);
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on the Pulsar nightly of shop: wait for it to end." });
    expect(other.status).toBe(200);
    expect(containers.status).toBe(200);
  });
});

describe("the global switch of the Pulsars", () => {
  it("pauses and resumes all the Pulsars through the CLI, and into Activity", async () => {
    const session = await signIn();
    for (const action of ["pause-all", "resume-all"]) {
      const response = await post(`/pulsars/${action}`, session);
      expect(response.status).toBe(200);
      expect(await response.json()).toMatchObject({
        entry: { action: `pulsars-${action}`, proto: null, service: null, result: "succeeded" },
      });
    }
    expect(fake.calls()).toEqual(["pulsar pause-all", "pulsar resume-all"]);
    expect(entries().map((entry) => entry.action)).toEqual(["pulsars-resume-all", "pulsars-pause-all"]);
  });

  it("is one action at a time, apart from the disk of Docker", async () => {
    const session = await signIn();
    fake.setDelay(0.3);
    const [first, second, disk] = await Promise.all([
      post("/pulsars/pause-all", session),
      post("/pulsars/resume-all", session),
      post("/docker/clean", session),
    ]);
    expect(first.status).toBe(200);
    expect(second.status).toBe(409);
    expect(await second.json()).toEqual({ error: "An action is already running on all the Pulsars: wait for it to end." });
    expect(disk.status).toBe(200);
  });
});

describe("the journal of an earlier Observatory", () => {
  it("gains the Pulsar of the actions, and keeps its entries", () => {
    const path = join(directory, "earlier.db");
    const db = new DatabaseSync(path);
    db.exec(`CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, action TEXT NOT NULL,
      proto TEXT, service TEXT, result TEXT NOT NULL, error TEXT, volumes TEXT)`);
    db.prepare("INSERT INTO activity (at, action, proto, service, result, error) VALUES (?, 'stop', 'shop', NULL, 'succeeded', NULL)").run(1000);
    db.close();
    const earlier = openActivityStore(path);
    earlier.record({ at: 2000, action: "pulsar-run", proto: "shop", service: null, pulsar: "nightly", result: "succeeded", error: null });
    expect(earlier.list(3000)).toEqual([
      { id: 2, at: 2000, action: "pulsar-run", proto: "shop", service: null, pulsar: "nightly", origin: "observatory", result: "succeeded", error: null },
      { id: 1, at: 1000, action: "stop", proto: "shop", service: null, origin: "observatory", result: "succeeded", error: null },
    ]);
    earlier.close();
  });
});
