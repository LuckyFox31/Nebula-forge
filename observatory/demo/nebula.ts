#!/usr/bin/env node
// The demo nebula CLI: the Observatory of the demo mode calls it in place of the real one
// (createApp's cli), once per command, with the state of the demo in NEBULA_DEMO_STATE. It answers
// with the same JSON and refusals as the real CLI (demo/cli.ts), and its actions take a moment
// (NEBULA_DEMO_DELAY_MS, 800 ms by default), to show them running.
import { setTimeout as sleep } from "node:timers/promises";
import { type UnreadableChart, unreadableMessage } from "./charts.ts";
import { DemoError, readsOnly, runDemoCommand } from "./cli.ts";
import { demoStepMs, installDuration } from "./repositories.ts";
import { readDemoState, unshareDemoProto, updateDemoState, writeDemoGuests } from "./state.ts";

const args = process.argv.slice(2);
const statePath = process.env.NEBULA_DEMO_STATE;
if (!statePath) {
  console.error("nebula: error: NEBULA_DEMO_STATE is not set: the demo CLI runs in the demo mode only");
  process.exit(1);
}

try {
  if (args[0] === "proto" && args[1] === "logs") await followLogs(args.slice(args.indexOf("--") + 1));
  else if (args[0] === "guests" && args[1] === "write") await writeGuests(args.find((arg) => arg.startsWith("--expect="))!.slice("--expect=".length));
  else {
    // nebula config write reads the file on its input, nebula config mcp set the server and its tokens, nebula proto env set
    // the value, as on Nebula.
    let input = "";
    // nebula proto install --accept the selection of the review screen, --check its subdomains and its ceiling, nebula
    // proto blueprint declare --mode=default the default marked as no secret.
    const reads =
      (args[0] === "config" && (args[1] === "write" || (args[1] === "mcp" && args[2] === "set"))) ||
      (args[0] === "proto" && args[1] === "env" && args[2] === "set") ||
      (args[0] === "chart" && args[1] === "write") ||
      (args[0] === "github" && (args[2] === "complete" || args.includes("--key"))) ||
      (args[0] === "proto" && args[1] === "blueprint" && args[2] === "declare" && args.includes("--mode=default")) ||
      (args[0] === "proto" && args[1] === "install" && (args.includes("--accept") || args.includes("--check")));
    if (reads) for await (const chunk of process.stdin) input += chunk;
    if (!readsOnly(args)) await sleep(Number(process.env.NEBULA_DEMO_DELAY_MS ?? 800));
    const output = readsOnly(args)
      ? runDemoCommand(readDemoState(statePath), args, Date.now(), input)
      : updateDemoState(statePath, (state) => runDemoCommand(state, args, Date.now(), input));
    // An installation seems to run its steps one after the other, as --progress shows them meanwhile.
    if (args[0] === "proto" && args[1] === "install" && args.includes("--accept")) {
      await sleep(installDuration(readDemoState(statePath), args[args.length - 1]!, demoStepMs()));
    }
    process.stdout.write(output);
    if (args[0] === "proto" && args[1] === "delete") unshareDemoProto(args[args.length - 1]!);
    // An unreadable Chart is printed all the same, then refused with the exit status 8, as on Nebula.
    if (args[0] === "chart" && args[1] === "show" && (JSON.parse(output) as { status: string }).status === "unreadable") {
      console.error(`nebula: error: ${unreadableMessage(JSON.parse(output) as UnreadableChart)}`);
      process.exit(8);
    }
    // A step of an installation failed: its result is printed all the same, with the exit status 7, as on Nebula.
    if (args[0] === "proto" && args[1] === "install" && args.includes("--accept") && !(JSON.parse(output) as { complete: boolean }).complete) {
      const name = args[args.length - 1]!;
      console.error(`nebula: error: the installation of ${name} is incomplete: the Proto is created; once the cause is fixed, run the step again`);
      process.exit(7);
    }
  }
} catch (error) {
  if (!(error instanceof DemoError)) throw error;
  console.error(`nebula: error: ${error.message}`);
  process.exit(error.status);
}

/** nebula guests write: the Observatory writes the Guests through it, as on Nebula; status 3 when they changed meanwhile. */
async function writeGuests(expected: string) {
  let text = "";
  for await (const chunk of process.stdin) text += chunk;
  if (!writeDemoGuests(expected, text)) {
    console.error(`nebula: error: ${process.env.NEBULA_DEMO_GUESTS} changed since it was read: read it again`);
    process.exit(3);
  }
}

/** The last lines of a service, made up, then a new one every two seconds while it runs, as docker compose logs --follow. */
async function followLogs([protoName, serviceName]: string[]) {
  const proto = readDemoState(statePath!).protos.find((candidate) => candidate.name === protoName);
  if (!proto) throw new DemoError(`no Proto named '${protoName}' in /home/dev/protos: see nebula proto list`);
  const service = proto.services.find((candidate) => candidate.name === serviceName);
  if (!service) throw new DemoError(`${protoName} has no service '${serviceName}'`);
  let at = Date.now() - 120 * 1500;
  let count = 0;
  const line = () => {
    count++;
    at += 1500;
    const time = new Date(at).toISOString();
    if (count % 17 === 0) return `${time} WARN  slow query on orders (412 ms)`;
    if (count % 41 === 0) return `${time} ERROR upstream timed out: connect ECONNREFUSED 172.18.0.7:5432`;
    const paths = ["/", "/cart", "/api/products?page=2", "/health", "/assets/app.js", "/api/orders"];
    return `${time} INFO  GET ${paths[count % paths.length]} 200 ${3 + ((count * 7) % 40)} ms`;
  };
  process.stdout.write(Array.from({ length: 120 }, line).join("\n") + "\n");
  if (service.state !== "running") return;
  for (;;) {
    await sleep(2000);
    at = Date.now() - 1500;
    process.stdout.write(`${line()}\n`);
  }
}
