import { MIN_PROTO_MEMORY, type CliProto, type PreviewProposal, type PrivilegeVerb, type ProtoService } from "../shared/protos.ts";
import { DEMO_MEMORY, DEMO_PROTO_MEMORY } from "./data.ts";
import { inUse } from "../shared/docker.ts";
import { PULSAR_MODELS, type CliPulsar, type PulseStatus } from "../shared/pulsars.ts";
import { pulseReport } from "./data.ts";
import { DemoError } from "./errors.ts";
import { nextPulse } from "./schedule.ts";
import { showConfig, writeConfig } from "./claude-config.ts";
import { changeMcp, forgetProtoMcp, showMcp } from "./mcp.ts";
import { changeEnv, envApplied, forgetProtoEnv, revealEnv, showEnv } from "./env.ts";
import { forgetProtoCharts, listCharts, removeChart, renameChart, showChart, writeChart } from "./charts.ts";
import { declareBlueprint, exportBlueprint, forgetProtoBlueprint, showBlueprint } from "./blueprint.ts";
import { completeConnection, createInAccount, NO_ORGANIZATION_CREATION, disconnectAccount, githubAccess, listConnections, reconnectAccount, reconnectWithKey, refreshConnections, startConnection } from "./github.ts";
import type { ConnectionKind, ConnectionLevel } from "../shared/github.ts";
import { addMarketplace, changePlugin, forgetProtoPlugins, removeMarketplace, showPlugins } from "./plugins.ts";
import type { PluginVerb } from "../shared/plugins.ts";
import { addSkills, inspectSkills, listSkills, removeSkill, updateSkills } from "./skills.ts";
import { addProtoRepository, checkInstall, demoStepMs, install, installProgress, listRepositories, planInstall } from "./repositories.ts";
import { DEMO_DOMAIN, type DemoProto, type DemoState } from "./state.ts";

// What the demo nebula CLI does with its arguments: the commands the Observatory calls, with the same
// JSON as the real CLI (roles/nebula_cli/files/nebula) and its refusals, on the state of the demo,
// which its actions change.

export { DemoError };

const NAME_PATTERN = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
const RESERVED_NAMES = ["code", "nebula", "dash", "vpn", "admin", "nursery"];
const GITHUB = "https://github.com/nebula-protos";

/** Whether a command only reads: it answers at once, where an action takes a moment. */
export function readsOnly(args: string[]): boolean {
  const words = args.filter((arg) => !arg.startsWith("-"));
  const command = words.slice(0, 2).join(" ");
  return (
    words.slice(0, 3).join(" ") === "config mcp show" ||
    words.slice(0, 3).join(" ") === "config plugin show" ||
    words.slice(0, 3).join(" ") === "github connection list" ||
    words.slice(0, 3).join(" ") === "proto env show" ||
    words.slice(0, 3).join(" ") === "proto env reveal" ||
    words.slice(0, 3).join(" ") === "proto blueprint show" ||
    ["chart list", "chart show", "proto list", "proto repositories", "volume list", "pulsar list", "pulse list", "pulse show", "skill list", "skill inspect", "config show"].includes(command) ||
    (command === "proto install" && (args.includes("--plan") || args.includes("--check") || args.includes("--progress"))) ||
    args.includes("--dry-run") ||
    args.includes("--propose")
  );
}

/** Runs a command of the CLI on the state, which it may change, with what it reads on its input, and gives what it prints. */
export function runDemoCommand(state: DemoState, args: string[], now: number, input = ""): string {
  const split = args.indexOf("--");
  const head = split < 0 ? args : args.slice(0, split);
  const names = split < 0 ? [] : args.slice(split + 1);
  const words = head.filter((arg) => !arg.startsWith("-"));
  const flags = head.filter((arg) => arg.startsWith("-"));
  const option = (name: string) => flags.find((flag) => flag.startsWith(`--${name}=`))?.slice(name.length + 3);
  const command = words.join(" ");

  switch (command) {
    case "proto list":
      return json({ protos: state.protos.map((proto) => ({ ...cliProto(proto), github_access: githubAccess(state, proto) })), nursery: state.nursery });
    case "proto create": {
      const account = option("account");
      if (account !== undefined) return json(createInAccount(state, names[0]!, account, (repository) => createProto(state, names[0]!, repository)));
      if (flags.includes("--local")) return createProto(state, names[0]!, null);
      // As the real CLI: no repository on GitHub while the organization of the Protos is not connected (ADR 0038).
      const home = listConnections(state).connections.find((each) => each.managed);
      if (!home) throw new DemoError(NO_ORGANIZATION_CREATION);
      return createProto(state, names[0]!, `${home.account}/${names[0]}`);
    }
    case "proto delete":
      return deleteProto(state, names[0]!, flags.includes("--volumes"));
    case "proto repositories":
      return json(listRepositories(state));
    case "proto install":
      if (flags.includes("--plan")) return json(planInstall(state, names[0]!, option("repository")));
      if (flags.includes("--check")) return json(checkInstall(state, names[0]!, input));
      if (flags.includes("--progress")) return json(installProgress(state, names[0]!, now, demoStepMs()));
      return json(
        install(state, names[0]!, option("repository"), option("retry"), input, now, {
          create: (name, repository) => createProto(state, name, repository),
          limit: (name, bytes) => limit(state, name, bytes),
          expose: (name, service, subdomain, port) => {
            const proto = findProto(state, name);
            if (!proto.ports[service]) proto.ports[service] = [port];
            expose(state, name, service, subdomain, port);
          },
        }),
      );
    case "proto start":
    case "proto stop":
    case "proto restart": {
      const done = lifecycle(state, words[1]!, names[0]!, names[1]);
      if (names[1] === undefined) envApplied(state, names[0]!);
      return done;
    }
    case "proto env show":
      findProto(state, names[0]!);
      return json(showEnv(state, names[0]!));
    case "proto env reveal":
      findProto(state, names[0]!);
      return json(revealEnv(state, names[0]!, names[1]!));
    case "proto env set":
    case "proto env generate":
    case "proto env remove":
      findProto(state, names[0]!);
      return changeEnv(state, words[2]!, names[0]!, names[1]!, option("expect")!, now, input, Number(option("length") ?? 32));
    case "chart list":
      findProto(state, names[0]!);
      return json(listCharts(state, names[0]!));
    case "chart show":
      findProto(state, names[0]!);
      return json(showChart(state, names[0]!, names[1]!));
    case "chart write":
      findProto(state, names[0]!);
      return writeChart(state, names[0]!, names[1]!, option("expect")!, input);
    case "chart rename":
      findProto(state, names[0]!);
      return renameChart(state, names[0]!, names[1]!, names[2]!, option("expect")!);
    case "chart remove":
      findProto(state, names[0]!);
      return removeChart(state, names[0]!, names[1]!, option("expect")!);
    case "proto blueprint show":
      findProto(state, names[0]!);
      return json(showBlueprint(state, names[0]!));
    case "proto blueprint export":
      return exportBlueprint(state, names[0]!, option("expect")!);
    case "proto blueprint declare":
      return declareBlueprint(state, names[0]!, option("expect")!, {
        variable: names[1],
        mode: option("mode") ?? "provide",
        description: option("description"),
        notSecret: flags.includes("--not-secret"),
        fromEnv: flags.includes("--from-env"),
        input,
      });
    case "proto expose":
      if (flags.includes("--propose")) return json(propose(state, names[0]!, names[1]!));
      return expose(state, names[0]!, names[1]!, option("subdomain")!, Number(option("port")));
    case "proto unexpose":
      return unexpose(state, names[0]!, names[1]!);
    case "session start":
    case "session stop":
    case "session restart":
      return session(state, words[1]!, names[0]!, now);
    case "code-server start":
    case "code-server stop":
      return codeServer(state, words[1]!, names[0]!);
    case "proto limit":
      return limit(state, names[0]!, flags.includes("--default") ? null : Number(option("memory")));
    case "github connection list":
      return json(listConnections(state));
    case "github connection refresh":
      return json(refreshConnections(state, now));
    case "github connection start":
      return json(
        startConnection(state, names[0]!, option("kind") as ConnectionKind, option("level") as ConnectionLevel, flags.includes("--create-repositories"), now, flags.includes("--organization")),
      );
    case "github connection disconnect":
      return json(disconnectAccount(state, names[0]!, flags.includes("--forget"), now));
    case "github connection reconnect":
      if (flags.includes("--key")) return json(reconnectWithKey(state, names[0]!, input, now));
      return json(reconnectAccount(state, names[0]!, option("level") as ConnectionLevel, flags.includes("--create-repositories"), now));
    case "github connection complete":
      return json(completeConnection(state, names[0]!, input, now));
    case "privileged approve":
    case "privileged deny":
    case "privileged grant":
    case "privileged revoke":
      return privilege(state, words[1] as PrivilegeVerb, names[0]!);
    case "docker clean": {
      if (flags.includes("--dry-run")) return json(state.clean);
      // What each prune would say it freed: all that the estimate counted. The disk of the demo shrinks by as much.
      const { images, containers, build_cache, total } = state.clean;
      state.freed = (state.freed ?? 0) + total;
      state.clean = { images: { count: 0, bytes: 0 }, containers: { count: 0, bytes: 0 }, build_cache: { count: 0, bytes: 0 }, total: 0 };
      const result = { images: images.bytes, containers: containers.bytes, build_cache: build_cache.bytes, freed: total };
      return flags.includes("--json") ? json(result) : "Freed the space.\n";
    }
    case "volume list":
      return json({ volumes: state.volumes });
    case "volume delete":
      return deleteVolume(state, names[0]!);
    case "volume prune":
      return prune(state, names);
    case "pulsar list":
      return json({ pulsars: listPulsars(state, names[0], now), paused: state.paused });
    case "pulsar create":
    case "pulsar edit":
      return savePulsar(state, words[1] === "create", names[0]!, names[1]!, flags, option);
    case "pulsar pause":
    case "pulsar resume":
    case "pulsar delete":
    case "pulsar run":
      return pulsarAction(state, words[1]!, names[0]!, names[1]!, now);
    case "pulsar pause-all":
    case "pulsar resume-all":
      state.paused = words[1] === "pause-all";
      return state.paused ? "Paused all the Pulsars.\n" : "Resumed all the Pulsars.\n";
    case "pulse list": {
      const [proto, pulsar] = names;
      const pulses = state.pulses
        .filter((pulse) => (proto === undefined || pulse.proto === proto) && (pulsar === undefined || pulse.pulsar === pulsar))
        .sort((a, b) => b.started.localeCompare(a.started))
        .map(({ output: _output, ...summary }) => summary);
      return json({ pulses });
    }
    case "pulse show": {
      const pulse = state.pulses.find((report) => report.id === names[0]);
      if (!pulse) throw new DemoError(`no Pulse '${names[0]}': see nebula pulse list`);
      return json(pulse);
    }
    case "skill list":
      return json({ skills: listSkills(state, skillLevel(state, option("proto")), flags.includes("--check")) });
    case "skill inspect":
      return json(inspectSkills(names[0]!));
    case "skill add": {
      const skills = flags.filter((flag) => flag.startsWith("--skill=")).map((flag) => flag.slice("--skill=".length));
      return addSkills(state, names[0]!, skills, skillLevel(state, option("proto")), now);
    }
    case "skill update": {
      const source = option("source");
      const what = source === undefined ? { name: names[0]! } : { address: source };
      return updateSkills(state, skillLevel(state, option("proto")), what, flags.includes("--force"), now);
    }
    case "skill remove":
      return removeSkill(state, names[0]!, skillLevel(state, option("proto")));
    case "config mcp show":
      return json(showMcp(state, option("proto") ?? null));
    case "config mcp set":
    case "config mcp remove":
      return changeMcp(state, option("proto") ?? null, names[0]!, option("expect")!, words[2] === "set" ? input : null, flags.includes("--new"));
    case "config plugin show":
      return json(showPlugins(state, option("proto") ?? null));
    case "config plugin marketplace add":
      return addMarketplace(state, option("proto") ?? null, names[0]!, option("ref") ?? null);
    case "config plugin marketplace remove":
      return removeMarketplace(state, option("proto") ?? null, names[0]!);
    case "config plugin install":
    case "config plugin enable":
    case "config plugin disable":
    case "config plugin update":
    case "config plugin uninstall":
      return changePlugin(state, option("proto") ?? null, words[2] as PluginVerb, names[0]!);
    case "config show":
      return json(showConfig(state, option("proto") ?? null));
    case "config write settings":
    case "config write claude-md":
      return writeConfig(state, words[2] as "settings" | "claude-md", option("proto") ?? null, option("expect")!, input);
    default:
      throw new DemoError(`the demo CLI does not know nebula ${args.join(" ")}`);
  }
}

function json(value: unknown): string {
  return `${JSON.stringify(value, null, 2)}\n`;
}

function cliProto({ ports: _ports, ...proto }: DemoProto): CliProto {
  return proto;
}

function checkLabel(name: string, kind = "name") {
  if (!NAME_PATTERN.test(name)) {
    throw new DemoError(`invalid ${kind} '${name}': use 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit`);
  }
  if (RESERVED_NAMES.includes(name)) throw new DemoError(`'${name}' is reserved by Nebula: choose another ${kind}`);
}

function findProto(state: DemoState, name: string): DemoProto {
  const proto = state.protos.find((candidate) => candidate.name === name);
  if (!proto) throw new DemoError(`no Proto named '${name}' in /home/dev/protos: see nebula proto list`);
  return proto;
}

function findService(proto: DemoProto, name: string): ProtoService {
  const service = proto.services.find((candidate) => candidate.name === name);
  if (!service) {
    throw new DemoError(`${proto.name} has no service '${name}': its services are ${proto.services.map((known) => known.name).join(", ")}`);
  }
  return service;
}

/** The subdomains of the Previews, with the Proto each one belongs to. */
function subdomains(state: DemoState): Map<string, string> {
  const taken = new Map<string, string>();
  for (const proto of state.protos) {
    for (const preview of proto.previews) taken.set(new URL(preview.url).hostname.split(".")[0]!, proto.name);
  }
  return taken;
}

/** A local Proto has no repository: null. */
function createProto(state: DemoState, name: string, repository: string | null = `nebula-protos/${name}`): string {
  checkLabel(name);
  if (state.protos.some((proto) => proto.name === name)) throw new DemoError(`a Proto named '${name}' already exists in /home/dev/protos`);
  const owner = subdomains(state).get(name);
  if (owner) throw new DemoError(`'${name}' is the subdomain of a Preview of ${owner}: ${name}.${DEMO_DOMAIN}`);
  state.protos.push({
    name,
    path: `/home/dev/protos/${name}`,
    status: "stopped",
    services: [],
    error: null,
    previews: [],
    session: "active",
    github: repository === null ? null : `https://github.com/${repository}`,
    memory: { limit: DEMO_PROTO_MEMORY, custom: false, default: DEMO_PROTO_MEMORY, used: null, oom_kills: 0 },
    ports: {},
  });
  state.protos.sort((a, b) => a.name.localeCompare(b.name));
  if (repository === `nebula-protos/${name}`) addProtoRepository(state, name);
  return `Created the Proto ${name}: its Claude session is ready.\n`;
}

/** The ceiling of memory of a Proto, its own or the default one again, with the refusals of the real CLI. */
function limit(state: DemoState, name: string, memory: number | null): string {
  const proto = findProto(state, name);
  const current = proto.memory ?? { limit: DEMO_PROTO_MEMORY, custom: false, default: DEMO_PROTO_MEMORY, used: null, oom_kills: 0 };
  if (memory !== null && !(Number.isSafeInteger(memory) && memory >= MIN_PROTO_MEMORY)) {
    throw new DemoError(`${memory} is too little for a Proto: its enclosure needs 512.0 MiB at least`);
  }
  if (memory !== null && memory > DEMO_MEMORY) {
    throw new DemoError(`${(memory / 2 ** 30).toFixed(1)} GiB is more than the memory of the server, ${(DEMO_MEMORY / 2 ** 30).toFixed(1)} GiB`);
  }
  proto.memory = { ...current, limit: memory ?? DEMO_PROTO_MEMORY, custom: memory !== null };
  return memory === null
    ? `${name} has the default ceiling of memory again: ${(DEMO_PROTO_MEMORY / 2 ** 30).toFixed(1)} GiB\n`
    : `${name} has a ceiling of memory of ${(memory / 2 ** 30).toFixed(1)} GiB, its enclosure and its containers together\n`;
}

/** What the owner decides of a Privileged Proto, with the refusals of the real CLI. */
function privilege(state: DemoState, verb: PrivilegeVerb, name: string): string {
  const proto = findProto(state, name);
  const request = proto.privileged_request ?? null;
  if ((verb === "approve" || verb === "deny") && !request) {
    throw new DemoError(`there is no request to make ${name} a Privileged Proto: nebula privileged list`);
  }
  if ((verb === "approve" || verb === "grant") && proto.privileged) throw new DemoError(`${name} is already a Privileged Proto`);
  if (verb === "revoke" && !proto.privileged) throw new DemoError(`${name} is not a Privileged Proto`);
  proto.privileged_request = null;
  if (verb === "deny") return `Refused the request to make ${name} a Privileged Proto\n`;
  proto.privileged = verb !== "revoke";
  if (proto.privileged) return `${name} is now a Privileged Proto: its Docker has no creation policy, on its own project\n`;
  // Its containers, made with its rights, are removed.
  for (const service of proto.services) service.state = "absent";
  proto.status = "stopped";
  return `Revoked the Privileged Proto ${name}: removed its containers, made with its rights; start it again, its compose file meets the creation policy once more\n`;
}

/** The level of --proto: null for --global, else a Proto that exists. */
function skillLevel(state: DemoState, proto: string | undefined): string | null {
  return proto === undefined ? null : findProto(state, proto).name;
}

function deleteProto(state: DemoState, name: string, volumes: boolean): string {
  findProto(state, name);
  state.protos = state.protos.filter((proto) => proto.name !== name);
  delete state.installs[name];
  state.skills = state.skills.filter((skill) => skill.proto !== name);
  forgetProtoMcp(state, name);
  forgetProtoPlugins(state, name);
  forgetProtoEnv(state, name);
  forgetProtoCharts(state, name);
  forgetProtoBlueprint(state, name);
  state.pulsars = state.pulsars.filter((pulsar) => pulsar.proto !== name);
  state.pulses = state.pulses.filter((pulse) => pulse.proto !== name);
  state.volumes = volumes
    ? state.volumes.filter((volume) => volume.proto !== name)
    : state.volumes.map((volume) => (volume.proto === name ? { ...volume, status: "orphan", containers: [] } : volume));
  return `Deleted the Proto ${name}.\n`;
}

function lifecycle(state: DemoState, verb: string, name: string, serviceName: string | undefined): string {
  const proto = findProto(state, name);
  if (proto.error) throw new DemoError(`Docker Compose cannot read the Proto ${name}: ${proto.error}`);
  if (proto.services.length === 0) throw new DemoError(`${name} has no compose file yet: its Claude session sets up the stack`);
  const services = serviceName === undefined ? proto.services : [findService(proto, serviceName)];
  for (const service of services) {
    service.state = verb === "stop" ? "exited" : "running";
    if (verb !== "stop" && service.health === "unhealthy") service.health = "starting";
  }
  const running = proto.services.filter((service) => service.state === "running").length;
  proto.status = running === proto.services.length ? "running" : running === 0 ? "stopped" : "partial";
  const containerState = (container: string) => {
    const service = proto.services.find((candidate) => container === `${name}-${candidate.name}-1`);
    return service ? (service.state === "running" ? "running" : "exited") : undefined;
  };
  for (const volume of state.volumes) {
    volume.containers = volume.containers.map((container) => ({ ...container, state: containerState(container.name) ?? container.state }));
  }
  return `${verb === "stop" ? "Stopped" : verb === "start" ? "Started" : "Restarted"} ${serviceName ?? name}.\n`;
}

function propose(state: DemoState, name: string, serviceName: string): PreviewProposal {
  const proto = findProto(state, name);
  findService(proto, serviceName);
  const ports = proto.ports[serviceName] ?? [];
  const existing = proto.previews.find((preview) => preview.service === serviceName);
  if (existing) {
    return {
      proto: name,
      service: serviceName,
      exposed: true,
      subdomain: new URL(existing.url).hostname.split(".")[0]!,
      subdomain_error: null,
      domain: DEMO_DOMAIN,
      port: existing.port,
      ports,
    };
  }
  const subdomain = proto.previews.length === 0 ? name : `${name}-${serviceName}`;
  const owner = subdomains(state).get(subdomain);
  return {
    proto: name,
    service: serviceName,
    exposed: false,
    subdomain,
    subdomain_error: owner ? `'${subdomain}' is the subdomain of a Preview of ${owner}: ${subdomain}.${DEMO_DOMAIN}` : null,
    domain: DEMO_DOMAIN,
    port: ports[0] ?? null,
    ports,
  };
}

function expose(state: DemoState, name: string, serviceName: string, subdomain: string, port: number): string {
  const proto = findProto(state, name);
  findService(proto, serviceName);
  checkLabel(subdomain, "subdomain");
  const owner = subdomains(state).get(subdomain);
  const own = proto.previews.find((preview) => preview.service === serviceName);
  if (owner && !(own && new URL(own.url).hostname.startsWith(`${subdomain}.`))) {
    throw new DemoError(`'${subdomain}' is the subdomain of a Preview of ${owner}: ${subdomain}.${DEMO_DOMAIN}`);
  }
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new DemoError(`invalid port '${port}': give a port from 1 to 65535`);
  proto.previews = [
    ...proto.previews.filter((preview) => preview.service !== serviceName),
    { service: serviceName, url: `https://${subdomain}.${DEMO_DOMAIN}`, port },
  ];
  return `Exposed ${serviceName} of ${name} on https://${subdomain}.${DEMO_DOMAIN}\n`;
}

function unexpose(state: DemoState, name: string, serviceName: string): string {
  const proto = findProto(state, name);
  if (!proto.previews.some((preview) => preview.service === serviceName)) {
    throw new DemoError(`${serviceName} of ${name} is not exposed: see nebula proto list`);
  }
  proto.previews = proto.previews.filter((preview) => preview.service !== serviceName);
  return `Removed the Preview of ${serviceName}.\n`;
}

function session(state: DemoState, verb: string, name: string, now: number): string {
  if (name === "nursery" && verb === "stop") throw new DemoError("the Nursery is never stopped: restart it instead");
  const target = name === "nursery" ? state.nursery : findProto(state, name);
  // A start of a running session leaves it as it was, as systemd does.
  if (verb === "stop") Object.assign(target, { session: "inactive", session_started: null });
  else if (verb === "restart" || target.session !== "active") Object.assign(target, { session: "active", session_started: new Date(now).toISOString() });
  return `The Claude session of ${name} is ${verb === "stop" ? "stopped" : "running"}.\n`;
}

function codeServer(state: DemoState, verb: string, name: string): string {
  const proto = findProto(state, name);
  // A start of a running code-server leaves it as it was, as the CLI does.
  proto.code_server = verb === "start" ? "running" : "stopped";
  const url = `https://code.${DEMO_DOMAIN}/${name}/`;
  return verb === "start" ? `Started the code-server of ${name}: ${url}\n` : `Stopped the code-server of ${name}\n`;
}

function deleteVolume(state: DemoState, name: string): string {
  const volume = state.volumes.find((candidate) => candidate.name === name);
  if (!volume) throw new DemoError(`no volume named '${name}': see nebula volume list`);
  if (inUse(volume)) {
    const running = volume.containers.filter((container) => container.state === "running").map((container) => container.name);
    throw new DemoError(`${name} is used by the running container ${running.join(", ")}: stop its Proto, then delete it`);
  }
  state.volumes = state.volumes.filter((candidate) => candidate !== volume);
  return `Deleted the volume ${name}.\n`;
}

function prune(state: DemoState, names: string[]): string {
  for (const name of names) {
    if (state.volumes.find((volume) => volume.name === name)?.status !== "orphan") {
      throw new DemoError(`${name} is not an orphan: nothing was deleted, see nebula volume list`);
    }
  }
  state.volumes = state.volumes.filter((volume) => !names.includes(volume.name));
  return `Deleted ${names.length} orphan volumes.\n`;
}

function listPulsars(state: DemoState, proto: string | undefined, now: number): CliPulsar[] {
  return state.pulsars
    .filter((pulsar) => proto === undefined || pulsar.proto === proto)
    .map((pulsar) => ({ ...pulsar, next: pulsar.enabled && !state.paused ? nextPulse(pulsar.schedule, now) : null }));
}

function findPulsar(state: DemoState, proto: string, name: string) {
  findProto(state, proto);
  const pulsar = state.pulsars.find((candidate) => candidate.proto === proto && candidate.name === name);
  if (!pulsar) throw new DemoError(`no Pulsar named '${name}' in ${proto}: see nebula pulsar list`);
  return pulsar;
}

function savePulsar(
  state: DemoState,
  creating: boolean,
  protoName: string,
  name: string,
  flags: string[],
  option: (name: string) => string | undefined,
): string {
  const proto = findProto(state, protoName);
  if (creating) {
    checkLabel(name, "Pulsar name");
    if (state.pulsars.some((pulsar) => pulsar.proto === protoName && pulsar.name === name)) {
      throw new DemoError(`${protoName} already has a Pulsar named '${name}': see nebula pulsar list ${protoName}`);
    }
  }
  const existing = creating ? undefined : findPulsar(state, protoName, name);
  const shell = option("shell");
  const claude = option("claude");
  const kind = shell !== undefined ? "shell" : claude !== undefined ? "claude" : existing?.kind ?? "shell";
  const text = shell ?? claude;
  if (text !== undefined && text.trim() === "") {
    throw new DemoError(kind === "shell" ? "empty command: give the command of the Pulsar with --shell" : "empty prompt: give the prompt of the Pulsar with --claude");
  }
  const schedule = option("schedule");
  if (schedule !== undefined) checkSchedule(schedule);
  const model = option("model");
  const maxTurns = option("max-turns");
  if (kind === "shell" && (model !== undefined || maxTurns !== undefined)) {
    throw new DemoError("--model and --max-turns are only for a claude Pulsar, given --claude <prompt>");
  }
  if (model !== undefined && !(PULSAR_MODELS as readonly string[]).includes(model)) {
    throw new DemoError(`unknown model '${model}': use ${PULSAR_MODELS.join(", ")}`);
  }
  const timeout = option("timeout");
  if (timeout !== undefined && !(Number(timeout) >= 1 && Number(timeout) <= 1440)) {
    throw new DemoError(`invalid maximum duration '${timeout}': give a number of minutes from 1 to 1440`);
  }
  if (maxTurns !== undefined && !(Number(maxTurns) >= 1 && Number(maxTurns) <= 500)) {
    throw new DemoError(`invalid number of turns '${maxTurns}': give a number from 1 to 500`);
  }
  const modify = flags.includes("--modify") ? true : flags.includes("--no-modify") ? false : existing?.modify ?? false;
  if (modify && proto.github === null) {
    throw new DemoError(`${protoName} has no repository on GitHub: a Pulsar that may modify pushes its branch there`);
  }
  const finalModel = model ?? existing?.model ?? "default";
  if (kind === "claude" && modify && finalModel === "haiku") {
    throw new DemoError("a claude Pulsar on haiku cannot modify: the auto mode does not run on haiku, choose sonnet or opus");
  }
  if (creating && schedule === undefined) throw new DemoError("give the schedule of the Pulsar with --schedule");

  const pulsar = existing ?? { proto: protoName, name, kind, schedule: schedule!, modify, timeout: 30, enabled: true };
  pulsar.kind = kind;
  if (kind === "shell") {
    pulsar.command = text ?? pulsar.command;
    delete pulsar.prompt;
    delete pulsar.model;
    delete pulsar.max_turns;
  } else {
    pulsar.prompt = text ?? pulsar.prompt;
    delete pulsar.command;
    pulsar.model = finalModel;
    pulsar.max_turns = maxTurns === undefined ? pulsar.max_turns ?? 50 : Number(maxTurns);
  }
  if (schedule !== undefined) pulsar.schedule = schedule;
  if (timeout !== undefined) pulsar.timeout = Number(timeout);
  pulsar.modify = modify;
  if (!existing) state.pulsars.push(pulsar);
  return `${existing ? "Changed" : "Created"} the Pulsar ${name} of ${protoName}.\n`;
}

/** Refuses what systemd-analyze calendar would refuse, as far as the demo can tell. */
function checkSchedule(schedule: string) {
  if (nextPulse(schedule, Date.now()) === null) {
    throw new DemoError(`invalid schedule '${schedule}': Failed to parse calendar specification '${schedule}': Invalid argument\nPlease give a calendar expression of systemd, such as '*-*-* 03:00:00'`);
  }
}

function pulsarAction(state: DemoState, verb: string, proto: string, name: string, now: number): string {
  const pulsar = findPulsar(state, proto, name);
  if (verb === "pause" || verb === "resume") pulsar.enabled = verb === "resume";
  if (verb === "delete") {
    state.pulsars = state.pulsars.filter((candidate) => candidate !== pulsar);
    state.pulses = state.pulses.filter((pulse) => !(pulse.proto === proto && pulse.pulsar === name));
  }
  if (verb === "run") {
    const status: PulseStatus = state.paused ? "skipped" : Math.random() < 0.75 ? "success" : "failure";
    state.pulses.push(pulseReport(pulsar, now, status));
  }
  return `Done: ${verb} ${proto}.${name}.\n`;
}
