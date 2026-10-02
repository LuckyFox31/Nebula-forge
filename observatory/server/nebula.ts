import { execFile } from "node:child_process";

// The nebula CLI is the only door of the actions (spec #42): the Observatory reads the state of the
// Protos through it, and will act through it. It runs as dev, like the Observatory.

/** A failure of the CLI, with its own message in English, to show as is. */
export class NebulaError extends Error {}

const ERROR_PREFIX = "nebula: error: ";

export function runNebula(command: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(command, args, { maxBuffer: 16 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (!error) return resolve(stdout);
      const message = stderr.trim().replace(ERROR_PREFIX, "") || `${command} ${args.join(" ")} failed: ${error.message}`;
      reject(new NebulaError(message));
    });
  });
}
