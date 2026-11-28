import { execFile } from "node:child_process";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { serve } from "@hono/node-server";
import { openActivityStore } from "./activity.ts";
import { createApp } from "./app.ts";
import { createSampler } from "./metrics.ts";
import { openMetricsStore } from "./metrics-store.ts";
import { openStore } from "./store.ts";
import { connectionsFingerprint, readRecoveryKit } from "./recovery-kit.ts";
import { FORGE_STATUS_FILE, readAvailable, readBaseParts, readVersion, VERSION_FILE } from "./version.ts";

// Started by the user unit of dev (observatory role), with:
//   NEBULA_OBSERVATORY_CONFIG  the configuration written by Ansible, readable by dev only;
//   STATE_DIRECTORY            set by systemd (StateDirectory=): the databases live there.
interface Config {
  listen: { host: string; port: number };
  passwordDigest: string;
  /** The nebula CLI, which reads the state of the Protos and acts on them. */
  cli: string;
  /** https://code.<domain>: each Proto links to its own code-server, under the prefix of its name, opened on its folder. */
  codeServerUrl: string;
  /** The folder of the Protos: the metrics count the containers of its folders. */
  protosDir: string;
  /** The installed version of Nebula, written by Ansible (nebula_cli role): /etc/nebula/version by default. */
  versionFile?: string;
  /** What the Forge lets the Observatory know of the base, a new version among it: /etc/nebula/forge-status.json by default. */
  forgeStatusFile?: string;
  /** The GitHub connections the CLI keeps, and the folder of the keys of their Apps, of which the Inbox reads the names
   * alone, to tell when the Recovery Kit no longer holds them: those of dev (~/.config/nebula) by default. */
  connectionsFile?: string;
  connectionKeysDir?: string;
  guests: {
    /** The state file of the Guests, backed up by restic. */
    file: string;
    /** The user unit that syncs them with Cloudflare Access, started after each change. */
    syncUnit: string;
    access: { ownerEmail: string };
  };
}

function required(name: string): string {
  const value = process.env[name];
  if (!value) {
    console.error(`${name} is not set: start the Observatory with its unit, nebula-observatory.service.`);
    process.exit(1);
  }
  return value;
}

const config = JSON.parse(readFileSync(required("NEBULA_OBSERVATORY_CONFIG"), "utf8")) as Config;
const stateDirectory = required("STATE_DIRECTORY");
const store = openStore(join(stateDirectory, "observatory.db"));
// A new password (sudo nebula configure password observatory) ends the sessions opened with the old one.
if (store.endSessionsOfAnotherPassword(config.passwordDigest)) {
  console.log("The password changed: every Device logs in again.");
}
// The metrics have a database of their own: purged after 7 days, never backed up.
const metricsStore = openMetricsStore(join(stateDirectory, "metrics.db"));
// Activity too: purged after 90 days, never backed up.
const activity = openActivityStore(join(stateDirectory, "activity.db"));
const sampler = createSampler({ store: metricsStore, protosDir: config.protosDir });
sampler.start();
const app = createApp({
  store,
  activity,
  passwordDigest: config.passwordDigest,
  cli: config.cli,
  codeServerUrl: config.codeServerUrl,
  metrics: sampler,
  publicDir: fileURLToPath(new URL("./public", import.meta.url)),
  guests: {
    file: config.guests.file,
    ownerEmail: config.guests.access.ownerEmail,
    startSync: () => startUserUnit(config.guests.syncUnit),
  },
  version: () => readVersion(config.versionFile ?? VERSION_FILE),
  available: (installed) => readAvailable(config.forgeStatusFile ?? FORGE_STATUS_FILE, installed),
  recoveryKit: () =>
    readRecoveryKit(config.forgeStatusFile ?? FORGE_STATUS_FILE, () =>
      connectionsFingerprint(
        config.connectionsFile ?? join(homedir(), ".config/nebula/connections.json"),
        config.connectionKeysDir ?? join(homedir(), ".config/nebula/connection-keys"),
      ),
    ),
  base: () => readBaseParts(config.forgeStatusFile ?? FORGE_STATUS_FILE),
});

/** Starts a user unit of dev, without waiting for it. */
function startUserUnit(unit: string): Promise<void> {
  return new Promise((resolve, reject) => {
    execFile("systemctl", ["--user", "start", "--no-block", unit], (error, _stdout, stderr) => {
      if (error) reject(new Error(stderr.trim() || error.message));
      else resolve();
    });
  });
}

const server = serve({ fetch: app.fetch, hostname: config.listen.host, port: config.listen.port }, (address) => {
  console.log(`Observatory listening on ${address.address}:${address.port}`);
});

for (const signal of ["SIGTERM", "SIGINT"] as const) {
  process.on(signal, () => {
    sampler.stop();
    server.close(() => {
      store.close();
      metricsStore.close();
      activity.close();
      process.exit(0);
    });
  });
}
