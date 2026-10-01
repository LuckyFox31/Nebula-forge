import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { serve } from "@hono/node-server";
import { createApp } from "./app.ts";
import { openStore } from "./store.ts";

// Started by the user unit of dev (observatory role), with:
//   NEBULA_OBSERVATORY_CONFIG  the configuration written by Ansible, readable by dev only;
//   STATE_DIRECTORY            set by systemd (StateDirectory=): the database lives there.
interface Config {
  listen: { host: string; port: number };
  passwordDigest: string;
  /** The nebula CLI, which reads the state of the Protos and acts on them. */
  cli: string;
  /** https://code.<domain>: each Proto links to it, opened on its folder. */
  codeServerUrl: string;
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
const store = openStore(join(required("STATE_DIRECTORY"), "observatory.db"));
const app = createApp({
  store,
  passwordDigest: config.passwordDigest,
  cli: config.cli,
  codeServerUrl: config.codeServerUrl,
  publicDir: fileURLToPath(new URL("./public", import.meta.url)),
});

const server = serve({ fetch: app.fetch, hostname: config.listen.host, port: config.listen.port }, (address) => {
  console.log(`Observatory listening on ${address.address}:${address.port}`);
});

for (const signal of ["SIGTERM", "SIGINT"] as const) {
  process.on(signal, () => {
    server.close(() => {
      store.close();
      process.exit(0);
    });
  });
}
