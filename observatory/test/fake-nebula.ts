import { appendFileSync, chmodSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { delimiter, join } from "node:path";
import type { CliProto, PreviewProposal } from "../shared/protos.ts";

// The nebula CLI is replaced by a fake one, first in the PATH: it logs its arguments, waits the
// seconds of FAKE_NEBULA_DELAY if any, then fails with the message of FAKE_NEBULA_FAILS like the
// real one, or prints the JSON of FAKE_NEBULA_PROTOS for proto list (the Protos and the Nursery), that of FAKE_NEBULA_PROPOSAL for
// proto expose --propose, a line for any other command.
// For proto logs, it writes its process ID in FAKE_NEBULA_LOGS_PID, then becomes a tail of the
// lines of FAKE_NEBULA_LOGS that follows those added after (checked every 50 ms rather than every
// second), like the real one becomes docker compose logs; or only prints them when
// FAKE_NEBULA_LOGS_END is set, like logs that end.
const FAKE_NEBULA = `#!/bin/sh
echo "$*" >> "$FAKE_NEBULA_LOG"
if [ -s "$FAKE_NEBULA_DELAY" ]; then
  sleep "$(cat "$FAKE_NEBULA_DELAY")"
fi
if [ -s "$FAKE_NEBULA_FAILS" ]; then
  echo "nebula: error: $(cat "$FAKE_NEBULA_FAILS")" >&2
  exit 1
fi
if [ "$1 $2" = "proto logs" ]; then
  echo $$ > "$FAKE_NEBULA_LOGS_PID"
  if [ -s "$FAKE_NEBULA_LOGS_END" ]; then
    cat "$FAKE_NEBULA_LOGS"
    exit 0
  fi
  exec tail -s 0.05 -n +1 -f "$FAKE_NEBULA_LOGS"
elif [ "$1 $2" = "proto list" ]; then
  cat "$FAKE_NEBULA_PROTOS"
elif [ "$1 $2 $3" = "proto expose --propose" ]; then
  cat "$FAKE_NEBULA_PROPOSAL"
else
  echo "Done"
fi
`;

export function proto(fields: Partial<CliProto> = {}): CliProto {
  return {
    name: "shop",
    path: "/home/dev/protos/shop",
    status: "running",
    services: [{ name: "web", state: "running", health: null }],
    error: null,
    previews: [{ service: "web", url: "https://shop.example.com", port: 80 }],
    session: "active",
    github: "https://github.com/my-protos/shop",
    ...fields,
  };
}

/** A proposal as nebula proto expose --propose gives it. */
export function proposal(fields: Partial<PreviewProposal> = {}): PreviewProposal {
  return {
    proto: "shop",
    service: "web",
    exposed: false,
    subdomain: "shop",
    subdomain_error: null,
    domain: "example.com",
    port: 3000,
    ports: [3000, 9229],
    ...fields,
  };
}

/**
 * Puts the fake CLI first in the PATH, its files in directory. The caller saves process.env before,
 * and restores it after the test.
 */
export function installFakeNebula(directory: string) {
  const bin = join(directory, "bin");
  mkdirSync(bin);
  writeFileSync(join(bin, "nebula"), FAKE_NEBULA);
  chmodSync(join(bin, "nebula"), 0o755);
  const files = {
    log: join(directory, "nebula.log"),
    protos: join(directory, "protos.json"),
    proposal: join(directory, "proposal.json"),
    fails: join(directory, "fails"),
    delay: join(directory, "delay"),
    logs: join(directory, "logs"),
    logsPid: join(directory, "logs.pid"),
    logsEnd: join(directory, "logs-end"),
  };
  for (const file of [files.log, files.fails, files.delay, files.logs, files.logsPid, files.logsEnd]) writeFileSync(file, "");
  process.env.PATH = `${bin}${delimiter}${process.env.PATH}`;
  process.env.FAKE_NEBULA_LOG = files.log;
  process.env.FAKE_NEBULA_PROTOS = files.protos;
  process.env.FAKE_NEBULA_PROPOSAL = files.proposal;
  process.env.FAKE_NEBULA_FAILS = files.fails;
  process.env.FAKE_NEBULA_DELAY = files.delay;
  process.env.FAKE_NEBULA_LOGS = files.logs;
  process.env.FAKE_NEBULA_LOGS_PID = files.logsPid;
  process.env.FAKE_NEBULA_LOGS_END = files.logsEnd;

  let protos = [proto()];
  let nursery: { session: string } | undefined = { session: "active" };
  const writeProtos = () => writeFileSync(files.protos, JSON.stringify({ protos, nursery }));

  const fake = {
    setProtos(next: CliProto[]) {
      protos = next;
      writeProtos();
    },
    /** The state of the session of the Nursery; undefined for a CLI older than it, which omits it. */
    setNursery(session: string | undefined) {
      nursery = session === undefined ? undefined : { session };
      writeProtos();
    },
    setProposal(proposal: PreviewProposal) {
      writeFileSync(files.proposal, JSON.stringify(proposal));
    },
    /** The message the CLI fails with from now on; "" to make it answer again. */
    setFailure(message: string) {
      writeFileSync(files.fails, message);
    },
    /** How long each call of the CLI takes from now on. */
    setDelay(seconds: number) {
      writeFileSync(files.delay, seconds ? String(seconds) : "");
    },
    /** Adds lines to the logs of the service: a follow prints them as they come. */
    addLogs(...lines: string[]) {
      appendFileSync(files.logs, lines.map((line) => `${line}\n`).join(""));
    },
    /** Makes the logs end after their lines from now on, rather than follow them. */
    endLogs() {
      writeFileSync(files.logsEnd, "1");
    },
    /** The process ID of the last proto logs, once it started. */
    logsPid(): number | null {
      const text = readFileSync(files.logsPid, "utf8").trim();
      return text ? Number(text) : null;
    },
    /** The arguments of each call, in order. */
    calls(): string[] {
      return readFileSync(files.log, "utf8").split("\n").filter(Boolean);
    },
  };
  writeProtos();
  fake.setProposal(proposal());
  return fake;
}
