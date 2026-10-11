import { execFile } from "node:child_process";

// The nebula CLI is the only door of the actions (spec #42): the Observatory reads the state of the
// Protos through it, and acts through it. It runs as dev, like the Observatory.

/** A failure of the CLI, with its own message in English, to show as is, its exit status, and what it printed all the same. */
export class NebulaError extends Error {
  readonly status: number | null;
  /** Its standard output: the result of nebula proto install, step by step, when a step failed. */
  readonly output: string;

  constructor(message: string, status: number | null = null, output = "") {
    super(message);
    this.status = status;
    this.output = output;
  }
}

const ERROR_PREFIX = "nebula: error: ";
// argparse refuses the arguments itself: its usage, then "nebula <command>: error: argument --x: <message>".
const ARGUMENT_ERROR = /^usage: [\s\S]*^nebula[a-z -]*: error: (?:argument [^:]+: )?/m;

/** Runs the CLI, with input on its standard input if given, and gives what it printed. */
export function runNebula(command: string, args: string[], input?: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = execFile(command, args, { maxBuffer: 16 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (!error) return resolve(stdout);
      reject(cliFailure(command, args, stderr, error.message, typeof error.code === "number" ? error.code : null, stdout));
    });
    // A CLI that exits before it reads its input (a refusal) closes the pipe: its exit says why, not the write.
    child.stdin?.on("error", () => {});
    if (input !== undefined) child.stdin?.end(input);
  });
}

/** The failure of a call of the CLI: what it wrote on its error output, else why it failed. */
export function cliFailure(command: string, args: string[], stderr: string, reason: string, status: number | null = null, stdout = ""): NebulaError {
  const message = stderr.trim().replace(ARGUMENT_ERROR, "").replace(ERROR_PREFIX, "");
  return new NebulaError(message || `${command} ${args.join(" ")} failed: ${reason}`, status, stdout);
}
