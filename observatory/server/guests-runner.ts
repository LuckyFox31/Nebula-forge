import { readFileSync, renameSync, writeFileSync } from "node:fs";
import type { ActivityStore } from "./activity.ts";
import type { CloudflareApi } from "./cloudflare.ts";
import { parseGuestsState, readGuestsText } from "./guests-state.ts";
import { type AccessSettings, type PendingRevocation, syncGuests } from "./guests-sync.ts";

// A run of the sync of the Guests, as its unit starts it: on its timer, after an action of the
// Observatory, and after nebula proto expose, unexpose and delete. Around the sync itself, it writes
// in Activity the Guests cut at their end, and alerts the phone when it fails.

/** While it keeps failing, the phone is alerted again after this long. */
export const ALERT_REPEAT_MS = 24 * 60 * 60 * 1000;
/** A state file changed during a run is synced again, this many times at most. */
const MAX_PASSES = 3;

export interface GuestsSyncOptions {
  api: CloudflareApi;
  /** The state file of the Guests, which the sync never writes. */
  guestsFile: string;
  /** What the sync keeps for itself: the revocations left to do, and whether it fails. */
  statusFile: string;
  settings: AccessSettings;
  /** The hostnames of the Previews of every Proto that exists, by name. */
  readPreviews(): Promise<Map<string, string[]>>;
  activity: ActivityStore;
  /** Tells the phone that the sync fails (monitoring role): fails when it cannot. */
  alert(): Promise<void>;
  now?: () => number;
  log?: (message: string) => void;
}

interface Status {
  pending: PendingRevocation[];
  /** When it started to fail; null while it succeeds. */
  failingSince: number | null;
  /** When the phone was last told of it; null since it succeeds. */
  alertedAt: number | null;
}

/** Runs the sync, and tells whether it succeeded. */
export async function runGuestsSync({
  api,
  guestsFile,
  statusFile,
  settings,
  readPreviews,
  activity,
  alert,
  now = Date.now,
  log = console.log,
}: GuestsSyncOptions): Promise<boolean> {
  const status = readStatus(statusFile);
  const save = () => writeStatus(statusFile, status);
  try {
    for (let pass = 1; pass <= MAX_PASSES; pass++) {
      const text = readGuestsText(guestsFile);
      const state = parseGuestsState(text, guestsFile);
      const report = await syncGuests(api, {
        state,
        previews: await readPreviews(),
        now: now(),
        settings,
        pending: status.pending,
        savePending(pending) {
          status.pending = pending;
          save();
        },
      });
      for (const guest of report.expired) {
        activity.record({ at: now(), action: "guest-expire", proto: null, service: null, guest, result: "succeeded", error: null });
      }
      log(
        `Synced ${state.guests.length} Guests with Cloudflare Access` +
          (report.revoked.length ? `; ended the sessions of ${report.revoked.join(", ")}` : "") +
          (report.removed.length ? `; removed ${report.removed.join(", ")} from Zero Trust` : ""),
      );
      // Changed meanwhile by the Observatory or the CLI: what was just synced may be stale already.
      if (readGuestsText(guestsFile) === text) break;
    }
    status.failingSince = null;
    status.alertedAt = null;
    save();
    return true;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    log(`The sync of the Guests with Cloudflare Access failed: ${message}`);
    const time = now();
    if (status.failingSince === null) {
      status.failingSince = time;
      activity.record({ at: time, action: "guests-sync", proto: null, service: null, result: "failed", error: message });
    }
    if (status.alertedAt === null || time - status.alertedAt >= ALERT_REPEAT_MS) {
      try {
        await alert();
        status.alertedAt = time;
      } catch (failure) {
        log(`Could not alert the phone: ${failure instanceof Error ? failure.message : String(failure)}`);
      }
    }
    save();
    return false;
  }
}

function readStatus(path: string): Status {
  try {
    const status = JSON.parse(readFileSync(path, "utf8")) as Partial<Status>;
    return {
      pending: Array.isArray(status.pending) ? status.pending : [],
      failingSince: typeof status.failingSince === "number" ? status.failingSince : null,
      alertedAt: typeof status.alertedAt === "number" ? status.alertedAt : null,
    };
  } catch {
    return { pending: [], failingSince: null, alertedAt: null };
  }
}

/** Replaced in one step, readable by dev only. */
function writeStatus(path: string, status: Status) {
  const temporary = `${path}.tmp`;
  writeFileSync(temporary, `${JSON.stringify(status, null, 2)}\n`, { mode: 0o600 });
  renameSync(temporary, path);
}
