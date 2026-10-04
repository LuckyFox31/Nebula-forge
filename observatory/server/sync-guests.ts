import { execFile } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { CliProto } from "../shared/protos.ts";
import { openActivityStore } from "./activity.ts";
import { createCloudflareApi } from "./cloudflare.ts";
import { runGuestsSync } from "./guests-runner.ts";
import type { AccessSettings } from "./guests-sync.ts";
import { runNebula } from "./nebula.ts";

// The sync of the Guests with Cloudflare Access, once (ADR 0020). Started by the user unit of dev
// nebula-guests-sync.service (observatory role): on its timer, after an action of the Observatory,
// and after nebula proto expose, unexpose and delete, which only start the unit. With:
//   NEBULA_OBSERVATORY_CONFIG  the configuration of the Observatory, written by Ansible, readable by dev only;
//   STATE_DIRECTORY            set by systemd (StateDirectory=): Activity, and the status of the sync.
interface Config {
  cli: string;
  cloudflare: { accountId: string; accessToken: string };
  guests: {
    /** The state file of the Guests, backed up by restic. */
    file: string;
    /** The system unit that tells the phone the sync fails (monitoring role), that dev may start. */
    alertUnit: string;
    access: AccessSettings;
  };
}

function required(name: string): string {
  const value = process.env[name];
  if (!value) {
    console.error(`${name} is not set: start the sync with its unit, nebula-guests-sync.service.`);
    process.exit(1);
  }
  return value;
}

const config = JSON.parse(readFileSync(required("NEBULA_OBSERVATORY_CONFIG"), "utf8")) as Config;
const stateDirectory = required("STATE_DIRECTORY");
const activity = openActivityStore(join(stateDirectory, "activity.db"));

const succeeded = await runGuestsSync({
  api: createCloudflareApi(config.cloudflare.accountId, config.cloudflare.accessToken),
  guestsFile: config.guests.file,
  statusFile: join(stateDirectory, "guests-sync.json"),
  settings: config.guests.access,
  readPreviews: () => readPreviews(config.cli),
  activity,
  alert: () => startUnit(config.guests.alertUnit),
});
activity.close();
process.exit(succeeded ? 0 : 1);

/** The hostnames of the Previews of every Proto, from nebula proto list --json. */
async function readPreviews(cli: string): Promise<Map<string, string[]>> {
  const { protos } = JSON.parse(await runNebula(cli, ["proto", "list", "--json"])) as { protos: CliProto[] };
  return new Map(protos.map((proto) => [proto.name, proto.previews.map((preview) => new URL(preview.url).hostname)]));
}

/** Starts a system unit, without waiting for it: polkit lets dev start this one only. */
function startUnit(unit: string): Promise<void> {
  return new Promise((resolve, reject) => {
    execFile("systemctl", ["--no-ask-password", "start", "--no-block", unit], (error, _stdout, stderr) => {
      if (error) reject(new Error(stderr.trim() || error.message));
      else resolve();
    });
  });
}
