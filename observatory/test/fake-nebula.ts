import { chmodSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { delimiter, join } from "node:path";
import type { CliProto } from "../shared/protos.ts";

// The nebula CLI is replaced by a fake one, first in the PATH: it logs its arguments, waits the
// seconds of FAKE_NEBULA_DELAY if any, then fails with the message of FAKE_NEBULA_FAILS like the
// real one, or prints the JSON of FAKE_NEBULA_PROTOS for proto list, a line for any other command.
const FAKE_NEBULA = `#!/bin/sh
echo "$*" >> "$FAKE_NEBULA_LOG"
if [ -s "$FAKE_NEBULA_DELAY" ]; then
  sleep "$(cat "$FAKE_NEBULA_DELAY")"
fi
if [ -s "$FAKE_NEBULA_FAILS" ]; then
  echo "nebula: error: $(cat "$FAKE_NEBULA_FAILS")" >&2
  exit 1
fi
if [ "$1 $2" = "proto list" ]; then
  cat "$FAKE_NEBULA_PROTOS"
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
    fails: join(directory, "fails"),
    delay: join(directory, "delay"),
  };
  writeFileSync(files.log, "");
  writeFileSync(files.fails, "");
  writeFileSync(files.delay, "");
  process.env.PATH = `${bin}${delimiter}${process.env.PATH}`;
  process.env.FAKE_NEBULA_LOG = files.log;
  process.env.FAKE_NEBULA_PROTOS = files.protos;
  process.env.FAKE_NEBULA_FAILS = files.fails;
  process.env.FAKE_NEBULA_DELAY = files.delay;

  const fake = {
    setProtos(protos: CliProto[]) {
      writeFileSync(files.protos, JSON.stringify({ protos }));
    },
    /** The message the CLI fails with from now on; "" to make it answer again. */
    setFailure(message: string) {
      writeFileSync(files.fails, message);
    },
    /** How long each call of the CLI takes from now on. */
    setDelay(seconds: number) {
      writeFileSync(files.delay, seconds ? String(seconds) : "");
    },
    /** The arguments of each call, in order. */
    calls(): string[] {
      return readFileSync(files.log, "utf8").split("\n").filter(Boolean);
    },
  };
  fake.setProtos([proto()]);
  return fake;
}
