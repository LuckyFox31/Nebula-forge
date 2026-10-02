import { spawn } from "node:child_process";
import { LOG_LINES, type LogMessage } from "../shared/logs.ts";
import { cliFailure } from "./nebula.ts";

// A line longer than this is cut in parts: a service that never ends its line fills no memory.
const MAX_LINE = 64 * 1024;
// What is kept of the error output of the CLI, for its message.
const MAX_STDERR = 16 * 1024;

/**
 * Follows the logs of a service of a Proto through nebula proto logs: its last LOG_LINES lines, then
 * each new one, until stopped. The CLI becomes docker compose logs, so stopping it stops the follow
 * on the server. The listener gets the lines as they come, then end or failure once the CLI exits.
 */
export function followLogs(cli: string, proto: string, service: string, listener: (message: LogMessage) => void) {
  // After "--", a name is never read as an option of the CLI.
  const args = ["proto", "logs", "--tail", String(LOG_LINES), "--follow", "--", proto, service];
  // A process group of its own: docker runs Compose as a plugin, in a process of its own, stopped
  // with it.
  const child = spawn(cli, args, { stdio: ["ignore", "pipe", "pipe"], detached: true });
  let stopped = false;
  let partial = "";
  let stderr = "";

  child.stdout.setEncoding("utf8");
  child.stdout.on("data", (chunk: string) => {
    const lines = (partial + chunk).split("\n");
    partial = lines.pop()!;
    if (partial.length > MAX_LINE) {
      lines.push(partial);
      partial = "";
    }
    if (lines.length > 0) listener({ event: "lines", data: { lines } });
  });
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (chunk: string) => {
    if (stderr.length < MAX_STDERR) stderr += chunk;
  });

  let done = false;
  function finish(message: LogMessage) {
    if (done || stopped) return;
    done = true;
    if (partial) listener({ event: "lines", data: { lines: [partial] } });
    listener(message);
  }
  child.on("error", (error) => finish({ event: "failure", data: { error: cliFailure(cli, args, "", error.message).message } }));
  child.on("close", (code, signal) => {
    if (code === 0) return finish({ event: "end", data: {} });
    const reason = signal ? `stopped by ${signal}` : `exit code ${code}`;
    finish({ event: "failure", data: { error: cliFailure(cli, args, stderr, reason).message } });
  });

  return function stop() {
    stopped = true;
    if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) return;
    try {
      process.kill(-child.pid, "SIGTERM");
    } catch {
      // Ended in the meantime.
    }
  };
}
