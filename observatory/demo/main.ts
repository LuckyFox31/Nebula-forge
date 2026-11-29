import { randomBytes, scryptSync } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { getRequestListener } from "@hono/node-server";
import { createServer as createVite } from "vite";
import { openActivityStore } from "../server/activity.ts";
import { createApp } from "../server/app.ts";
import { openStore } from "../server/store.ts";
import { pastActivity } from "./activity.ts";
import { DEMO_AVAILABLE, DEMO_BASE, DEMO_OWNER, DEMO_RECOVERY_KIT, DEMO_VERSION, seed, seedGuests } from "./data.ts";
import { CONNECT_PAGE, INSTALLED_PATH, RETURN_PATH } from "../shared/github.ts";
import { DEMO_GITHUB, DEMO_INSTALL, installConnection } from "./github.ts";
import { createDemoMetrics } from "./metrics.ts";
import { readDemoState, updateDemoState, writeDemoState, DEMO_TIMEZONE } from "./state.ts";

// The demo mode of the Observatory (scripts/observatory-npm.sh run demo): the real server, createApp,
// on the demo nebula CLI and demo metrics, and the interface served by the development server of
// Vite, which reloads it at each change of its sources. Everything lives in this process and a
// temporary folder, gone when it stops. Never part of a build: nothing of the server or of the
// interface imports it.

const PASSWORD = "nebula-demo";
const HOST = process.env.NEBULA_DEMO_HOST ?? "127.0.0.1";
const PORT = 5173;
const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const directory = mkdtempSync(join(tmpdir(), "nebula-demo-"));
const statePath = join(directory, "state.json");
process.env.NEBULA_DEMO_STATE = statePath;
writeDemoState(statePath, seed(Date.now()));
// The Guests: the server writes their state file as on Nebula; the demo CLI takes a deleted Proto out of it.
const guestsPath = join(directory, "guests.json");
process.env.NEBULA_DEMO_GUESTS = guestsPath;
writeFileSync(guestsPath, JSON.stringify(seedGuests(Date.now()), null, 2));

/** The digest of the password, in the format of the role (ADR 0017), with a lighter scrypt. */
function digest(password: string): string {
  const salt = randomBytes(16);
  const key = scryptSync(password, salt, 32, { N: 16384, r: 8, p: 1 });
  return `scrypt$16384$8$1$${salt.toString("base64url")}$${key.toString("base64url")}`;
}

const store = openStore(join(directory, "observatory.db"));
const activity = openActivityStore(join(directory, "activity.db"));
// Some past actions, failed ones among them, one asked from the CLI, so that Activity is not empty.
const now = Date.now();
const past = [
  // The last cleans of Docker, with the bytes each freed: the page Clean up lists them.
  { at: now - 26 * DAY, action: "docker-clean", proto: null, service: null, freed: 900_000_000, result: "succeeded", error: null },
  { at: now - 12 * DAY, action: "docker-clean", proto: null, service: null, freed: 4_800_000_000, result: "succeeded", error: null },
  { at: now - 27 * HOUR, action: "docker-clean", proto: null, service: null, freed: 2_100_000_000, result: "succeeded", error: null },
  { at: now - 26 * HOUR, action: "create", proto: "notes", service: null, result: "succeeded", error: null },
  // notes asked from its Claude session to become a Privileged Proto (the warden wrote it), and the owner approved it.
  { at: now - 25 * HOUR, action: "privileged-request", proto: "notes", service: null, origin: "session", reason: "its app runs the code of its users in containers of their own: Docker in Docker", result: "succeeded", error: null },
  { at: now - 24 * HOUR, action: "privileged-approve", proto: "notes", service: null, reason: "its app runs the code of its users in containers of their own: Docker in Docker", result: "succeeded", error: null },
  { at: now - 20 * HOUR, action: "expose", proto: "shop", service: "api", result: "succeeded", error: null },
  { at: now - 7 * HOUR, action: "pulsar-create", proto: "shop", service: null, pulsar: "deps-update", result: "succeeded", error: null },
  // The owner gave shop more memory than the default, and held atlas to 2 GiB (ADR 0032).
  { at: now - 6 * HOUR, action: "memory-limit", proto: "shop", service: null, result: "succeeded", error: null },
  { at: now - 6 * HOUR + MINUTE, action: "memory-limit", proto: "atlas", service: null, result: "succeeded", error: null },
  { at: now - 5 * HOUR, action: "volume-delete", proto: null, service: null, volumes: ["atlas_pgdata"], result: "failed", error: "atlas_pgdata is used by the running container atlas-db-1: stop its Proto, then delete it" },
  { at: now - 4 * HOUR, action: "guest-invite", proto: null, service: null, guest: "alice@client.example", protos: ["shop"], result: "succeeded", error: null },
  { at: now - 3 * HOUR, action: "stop", proto: "blog", service: null, result: "succeeded", error: null },
  { at: now - 150 * MINUTE, action: "sharing-mfa-on", proto: "shop", service: null, result: "succeeded", error: null },
  { at: now - 2 * HOUR, action: "restart", proto: "atlas", service: "tiles", result: "failed", error: "could not restart atlas: service \"tiles\" exited with code 137" },
  // Asked by the Claude session of atlas from its enclosure: the warden wrote it, the refusal of the guard of the CLI included.
  { at: now - 90 * MINUTE, action: "start", proto: "atlas", service: null, origin: "session", result: "failed", error: "the compose file of atlas is refused: it would give a container root on the server, or reach out of the Proto. Fix each line in the compose file, then try again:\n  tiles: privileged: gives the container root on the server; remove it\n  tiles: volumes: /var/run/docker.sock: mounts /var/run/docker.sock, the socket of Docker: the container would drive Docker, and so be root on the server; remove this mount" },
  // Asked by docker compose in the Claude session of atlas: the warden wrote the refusal itself.
  { at: now - 60 * MINUTE, action: "docker", proto: "atlas", service: "tiles", origin: "docker", result: "failed", error: "the container atlas-tiles-1 of atlas is refused: it would give a container root on the server, or reach out of the Proto. Fix each line in the compose file, then try again:\n  tiles: network_mode: puts the container on the network of the server; remove it: the services of a compose file share its default network\nIf atlas truly needs it, ask for a Privileged Proto, which lifts these restrictions: nebula privileged request atlas --reason '<why>'; the owner of Nebula approves it from the Observatory." },
  { at: now - 50 * MINUTE, action: "expose", proto: "atlas", service: "tiles", origin: "session", result: "succeeded", error: null },
  // Asked by the Claude session of atlas from its enclosure, on another Proto: the warden refused it.
  { at: now - 45 * MINUTE, action: "nebula", proto: "atlas", service: null, origin: "session", result: "failed", error: "the enclosure of atlas acts on atlas alone: nebula proto stop shop is refused." },
  // Asked by the Nursery from its enclosure: the warden wrote the creation, and refused it the inside of a Proto.
  { at: now - 44 * MINUTE, action: "create", proto: "sketch", service: null, origin: "nursery", result: "succeeded", error: null },
  { at: now - 43 * MINUTE, action: "nebula", proto: null, service: null, origin: "nursery", result: "failed", error: "nebula proto show shop is refused in the Nursery: the Nursery creates and lists the Protos, and never sees into one: the Claude session of a Proto acts on it, from its enclosure. Here, nebula offers proto create and proto list: nebula --help." },
  // Then the session of atlas asked for a Privileged Proto: the request waits for the owner.
  { at: now - 42 * MINUTE, action: "privileged-request", proto: "atlas", service: null, origin: "session", reason: "tiles renders the maps with Docker in Docker, which needs a privileged container", result: "succeeded", error: null },
  { at: now - 40 * MINUTE, action: "pulsars-resume-all", proto: null, service: null, result: "succeeded", error: null },
  { at: now - 30 * MINUTE, action: "skill-add", proto: null, service: null, skills: ["grilling", "tdd"], source: "mattpocock/skills", result: "succeeded", error: null },
  { at: now - 20 * MINUTE, action: "skill-add", proto: "shop", service: null, skills: ["deploy-stellar"], source: "nebula-protos/house-skills", result: "succeeded", error: null },
  { at: now - 15 * MINUTE, action: "skill-update", proto: "shop", service: null, skills: ["review-checklist"], result: "succeeded", error: null },
  // The owner connected an organization, then could not do it twice.
  { at: now - 14 * MINUTE, action: "connection-complete", proto: null, service: null, account: "acme-studio", result: "succeeded", error: null },
  { at: now - 50 * MINUTE, action: "connection-disconnect", proto: null, service: null, account: "former-client", result: "succeeded", error: null },
  { at: now - 13 * MINUTE, action: "connection-start", proto: null, service: null, account: "acme-studio", result: "failed", error: "acme-studio is already connected (3f2a9c1d0e8b)" },
  { at: now - 12 * MINUTE, action: "session-restart", proto: "nursery", service: null, result: "succeeded", error: null },
] as const;
// Before them, a few actions a day over the 90 days kept, for the calendar of the Activity page and its pages.
for (const entry of pastActivity(now)) activity.record(entry);
for (const entry of past) {
  activity.record({
    ...entry,
    volumes: "volumes" in entry ? [...entry.volumes] : undefined,
    protos: "protos" in entry ? [...entry.protos] : undefined,
    skills: "skills" in entry ? [...entry.skills] : undefined,
  });
}

const metrics = createDemoMetrics(
  () => readDemoState(statePath).protos.filter((proto) => proto.status !== "stopped").map((proto) => proto.name),
  () => readDemoState(statePath).freed ?? 0,
);
const app = createApp({
  store,
  activity,
  passwordDigest: digest(PASSWORD),
  remoteAddress: () => "127.0.0.1",
  cli: fileURLToPath(new URL("./nebula.ts", import.meta.url)),
  codeServerUrl: "https://code.example.com",
  metrics,
  protosIntervalMs: 2000,
  timezone: DEMO_TIMEZONE,
  // No Cloudflare in the demo: the sync has nothing to start.
  guests: { file: guestsPath, ownerEmail: DEMO_OWNER, startSync: async () => {} },
  // The disk of the demo, less what its cleans freed: before and after a clean.
  disk: async () => metrics.disk(),
  // GitHub is faked by this server (DEMO_GITHUB): no real page of GitHub opens.
  githubUrl: "",
  version: () => DEMO_VERSION,
  available: () => DEMO_AVAILABLE,
  recoveryKit: () => DEMO_RECOVERY_KIT,
  base: () => DEMO_BASE,
});

// The cookie of the session is __Host- and Secure, which some browsers refuse over http://localhost:
// renamed on its way, in the demo only.
const REAL_COOKIE = "__Host-observatory_session=";
const DEMO_COOKIE = "observatory_demo_session=";
const api = getRequestListener(async (request) => {
  const headers = new Headers(request.headers);
  const cookie = headers.get("Cookie");
  if (cookie) headers.set("Cookie", cookie.replaceAll(DEMO_COOKIE, REAL_COOKIE));
  const response = await app.fetch(new Request(request, { headers }));
  const cookies = response.headers.getSetCookie();
  if (cookies.length === 0) return response;
  const rewritten = new Headers(response.headers);
  rewritten.delete("Set-Cookie");
  for (const value of cookies) rewritten.append("Set-Cookie", value.replace(REAL_COOKIE, DEMO_COOKIE).replace(/; Secure/i, ""));
  return new Response(response.body, { status: response.status, headers: rewritten });
});

const server = createServer((request, response) => {
  // GitHub as the demo fakes it: it makes the App asked for, and comes back with a code and the state, as the real one.
  if (request.url?.startsWith(`${DEMO_GITHUB}?`)) {
    const state = new URL(request.url, "http://localhost").searchParams.get("state") ?? "";
    response.writeHead(303, { Location: `${RETURN_PATH}?code=demo&state=${encodeURIComponent(state)}` });
    return void response.end();
  }
  if (request.url?.startsWith(`${DEMO_INSTALL}?`)) {
    const id = new URL(request.url, "http://localhost").searchParams.get("id") ?? "";
    updateDemoState(statePath, (state) => installConnection(state, id));
    response.writeHead(303, { Location: INSTALLED_PATH });
    return void response.end();
  }
  if (request.url?.startsWith("/api/") || request.url?.startsWith(CONNECT_PAGE)) return void api(request, response);
  vite.middlewares(request, response);
});
const vite = await createVite({
  root: fileURLToPath(new URL("..", import.meta.url)),
  appType: "spa",
  server: { middlewareMode: true, hmr: { server } },
});

server.listen(PORT, HOST, () => {
  console.log(`
  Observatory demo: http://localhost:${PORT}
  Password:         ${PASSWORD}

  Sample data, changed by the actions; metrics every 5 s. Ctrl-C stops it, and forgets everything.
`);
});

function stop() {
  metrics.stop();
  void vite.close();
  server.close();
  store.close();
  activity.close();
  rmSync(directory, { recursive: true, force: true });
  process.exit(0);
}
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
