import { execFile } from "node:child_process";

// The nebula CLI is the only door of the actions (spec #42): the Observatory reads the state of the
// Protos through it, and acts through it. It runs as dev, like the Observatory.

/** A failure of the CLI, with its own message in English, to show as is. */
export class NebulaError extends Error {}

const ERROR_PREFIX = "nebula: error: ";

export function runNebula(command: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(command, args, { maxBuffer: 16 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (!error) return resolve(stdout);
      reject(cliFailure(command, args, stderr, error.message));
    });
  });
}

/** The failure of a call of the CLI: what it wrote on its error output, else why it failed. */
export function cliFailure(command: string, args: string[], stderr: string, reason: string): NebulaError {
  return new NebulaError(stderr.trim().replace(ERROR_PREFIX, "") || `${command} ${args.join(" ")} failed: ${reason}`);
}
