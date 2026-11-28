import { readFileSync } from "node:fs";

/** Where Ansible writes the installed version of Nebula, one for the CLI, the warden and the Observatory (ADR 0040). */
export const VERSION_FILE = "/etc/nebula/version";

/** The installed version of Nebula, read again at each call: an update changes it without restarting the Observatory. */
export function readVersion(file: string = VERSION_FILE): string | null {
  try {
    return readFileSync(file, "utf8").trim() || null;
  } catch {
    return null;
  }
}
