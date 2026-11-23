import { appendFileSync, chmodSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { delimiter, join } from "node:path";
import type { CleanEstimate, CleanResult, Volume } from "../shared/docker.ts";
import type { CliProto, PreviewProposal } from "../shared/protos.ts";
import type { CliPulsar, PulseReport, PulseSummary } from "../shared/pulsars.ts";
import type { ClaudeConfig } from "../shared/claude-config.ts";
import type { McpConfig } from "../shared/mcp.ts";
import type { ProtoEnv } from "../shared/env.ts";
import type { ProtoBlueprint } from "../shared/blueprint.ts";
import type { Chart, ChartList, ChartSummary } from "../shared/charts.ts";
import type { PluginConfig } from "../shared/plugins.ts";
import type { InstalledSkill, SkillSource } from "../shared/skills.ts";
import type { ConnectionStart, CreatedProto, DisconnectedAccount, Disconnection, GithubConnection } from "../shared/github.ts";
import { INSTALL_STEPS, type InstallPlan, type InstallResult, type Repository, type RepositoryAccount, type SelectionCheck } from "../shared/repositories.ts";

// The nebula CLI is replaced by a fake one, first in the PATH: it logs its arguments, waits the
// seconds of FAKE_NEBULA_DELAY if any, then fails with the message of FAKE_NEBULA_FAILS like the
// real one, with the exit status of FAKE_NEBULA_FAILS_STATUS (1 when empty), or with the error output of FAKE_NEBULA_RAW_FAILS as is, like argparse; or prints the
// JSON of FAKE_NEBULA_PROTOS for proto list (the Protos and the Nursery), that of FAKE_NEBULA_PROPOSAL for proto expose --propose, that of FAKE_NEBULA_CLEAN for docker clean
// --dry-run, that of FAKE_NEBULA_CLEANED for docker clean --json, that of FAKE_NEBULA_VOLUMES for volume list, that of FAKE_NEBULA_PULSARS for pulsar
// list, that of FAKE_NEBULA_PULSES for pulse list, that of FAKE_NEBULA_REPORT for pulse show; writes
// its input in FAKE_NEBULA_GUESTS for guests write, whatever it expects; prints the JSON of
// FAKE_NEBULA_SKILLS for skill list, that of FAKE_NEBULA_SKILL_SOURCE for skill inspect, that of FAKE_NEBULA_CONFIG for
// config show; writes its input in FAKE_NEBULA_CONFIG_WRITTEN for config write, whatever it expects; prints the JSON of
// FAKE_NEBULA_MCP for config mcp show; writes its input in FAKE_NEBULA_MCP_WRITTEN for config mcp set; prints the JSON of
// FAKE_NEBULA_PLUGINS for config plugin show; that of FAKE_NEBULA_ENV for proto env show, that of FAKE_NEBULA_ENV_VALUE for
// proto env reveal; writes its input in FAKE_NEBULA_ENV_WRITTEN for proto env set; prints the JSON of
// FAKE_NEBULA_REPOSITORIES for proto repositories, that of FAKE_NEBULA_PLAN for proto install --plan; writes its input in
// FAKE_NEBULA_INSTALL_WRITTEN for proto install --accept, then prints the result of FAKE_NEBULA_INSTALL, and fails with
// the exit status 7 and the message of FAKE_NEBULA_INSTALL_INCOMPLETE when it is set, as when a step failed; writes its
// input in FAKE_NEBULA_CHECK_WRITTEN for proto install --check, then prints the JSON of FAKE_NEBULA_CHECK; prints the
// JSON of FAKE_NEBULA_PROGRESS for proto install --progress; prints the
// JSON of FAKE_NEBULA_BLUEPRINT for proto blueprint show; writes its input in FAKE_NEBULA_BLUEPRINT_WRITTEN for proto
// blueprint declare --mode=default; prints the JSON of FAKE_NEBULA_CHARTS for chart list, that of FAKE_NEBULA_CHART for chart
// show, then fails with the exit status 8 and the message of FAKE_NEBULA_CHART_UNREADABLE when it is set, as for an
// unreadable Chart; writes its input in FAKE_NEBULA_CHART_WRITTEN for chart write; prints the JSON of
// FAKE_NEBULA_CREATED for proto create --json, that of FAKE_NEBULA_CONNECTIONS for github connection list and refresh, that of FAKE_NEBULA_CONNECTION_START for github
// connection start; writes its input in FAKE_NEBULA_CONNECTION_CODE for github connection complete, then prints the JSON
// of FAKE_NEBULA_CONNECTION, as github connection reconnect --key does, and disconnect without an input; without --key,
// reconnect prints what a start does; a line for any other command.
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
  exit "$(cat "$FAKE_NEBULA_FAILS_STATUS")"
fi
if [ -s "$FAKE_NEBULA_RAW_FAILS" ]; then
  cat "$FAKE_NEBULA_RAW_FAILS" >&2
  exit 2
fi
if [ "$1 $2" = "proto logs" ]; then
  echo $$ > "$FAKE_NEBULA_LOGS_PID"
  if [ -s "$FAKE_NEBULA_LOGS_END" ]; then
    cat "$FAKE_NEBULA_LOGS"
    exit 0
  fi
  exec tail -s 0.05 -n +1 -f "$FAKE_NEBULA_LOGS"
elif [ "$1 $2" = "proto repositories" ]; then
  cat "$FAKE_NEBULA_REPOSITORIES"
elif [ "$1 $2 $3" = "proto install --plan" ]; then
  cat "$FAKE_NEBULA_PLAN"
elif [ "$1 $2 $3" = "proto install --progress" ]; then
  cat "$FAKE_NEBULA_PROGRESS"
elif [ "$1 $2 $3" = "proto install --check" ]; then
  cat > "$FAKE_NEBULA_CHECK_WRITTEN"
  cat "$FAKE_NEBULA_CHECK"
elif [ "$1 $2 $3" = "proto install --accept" ]; then
  cat > "$FAKE_NEBULA_INSTALL_WRITTEN"
  cat "$FAKE_NEBULA_INSTALL"
  if [ -s "$FAKE_NEBULA_INSTALL_INCOMPLETE" ]; then
    echo "nebula: error: $(cat "$FAKE_NEBULA_INSTALL_INCOMPLETE")" >&2
    exit 7
  fi
elif [ "$1 $2" = "proto list" ]; then
  cat "$FAKE_NEBULA_PROTOS"
elif [ "$1 $2 $3" = "proto expose --propose" ]; then
  cat "$FAKE_NEBULA_PROPOSAL"
elif [ "$1 $2 $3" = "docker clean --dry-run" ]; then
  cat "$FAKE_NEBULA_CLEAN"
elif [ "$1 $2 $3" = "docker clean --json" ]; then
  cat "$FAKE_NEBULA_CLEANED"
elif [ "$1 $2" = "volume list" ]; then
  cat "$FAKE_NEBULA_VOLUMES"
elif [ "$1 $2" = "pulsar list" ]; then
  cat "$FAKE_NEBULA_PULSARS"
elif [ "$1 $2" = "pulse list" ]; then
  cat "$FAKE_NEBULA_PULSES"
elif [ "$1 $2" = "pulse show" ]; then
  cat "$FAKE_NEBULA_REPORT"
elif [ "$1 $2" = "skill list" ]; then
  cat "$FAKE_NEBULA_SKILLS"
elif [ "$1 $2" = "skill inspect" ]; then
  cat "$FAKE_NEBULA_SKILL_SOURCE"
elif [ "$1 $2 $3" = "proto env show" ]; then
  cat "$FAKE_NEBULA_ENV"
elif [ "$1 $2 $3" = "proto env reveal" ]; then
  cat "$FAKE_NEBULA_ENV_VALUE"
elif [ "$1 $2 $3" = "proto env set" ]; then
  cat > "$FAKE_NEBULA_ENV_WRITTEN"
  echo "Set"
elif [ "$1 $2 $3" = "proto blueprint show" ]; then
  cat "$FAKE_NEBULA_BLUEPRINT"
elif [ "$1 $2 $3" = "proto blueprint declare" ]; then
  case "$*" in *--mode=default*) cat > "$FAKE_NEBULA_BLUEPRINT_WRITTEN" ;; esac
  echo "Declared"
elif [ "$1 $2" = "chart list" ]; then
  cat "$FAKE_NEBULA_CHARTS"
elif [ "$1 $2" = "chart show" ]; then
  cat "$FAKE_NEBULA_CHART"
  if [ -s "$FAKE_NEBULA_CHART_UNREADABLE" ]; then
    echo "nebula: error: $(cat "$FAKE_NEBULA_CHART_UNREADABLE")" >&2
    exit 8
  fi
elif [ "$1 $2" = "chart write" ]; then
  cat > "$FAKE_NEBULA_CHART_WRITTEN"
  echo "Wrote"
elif [ "$1 $2 $3" = "config mcp show" ]; then
  cat "$FAKE_NEBULA_MCP"
elif [ "$1 $2 $3" = "config plugin show" ]; then
  cat "$FAKE_NEBULA_PLUGINS"
elif [ "$1 $2 $3" = "config mcp set" ]; then
  cat > "$FAKE_NEBULA_MCP_WRITTEN"
  echo "Wrote"
elif [ "$1 $2" = "config show" ]; then
  cat "$FAKE_NEBULA_CONFIG"
elif [ "$1 $2" = "config write" ]; then
  cat > "$FAKE_NEBULA_CONFIG_WRITTEN"
  echo "Wrote"
elif [ "$1 $2 $3" = "proto create --json" ]; then
  cat "$FAKE_NEBULA_CREATED"
elif [ "$1 $2 $3" = "github connection list" ] || [ "$1 $2 $3" = "github connection refresh" ]; then
  cat "$FAKE_NEBULA_CONNECTIONS"
elif [ "$1 $2 $3" = "github connection start" ]; then
  cat "$FAKE_NEBULA_CONNECTION_START"
elif [ "$1 $2 $3" = "github connection complete" ]; then
  cat > "$FAKE_NEBULA_CONNECTION_CODE"
  cat "$FAKE_NEBULA_CONNECTION"
elif [ "$1 $2 $3" = "github connection disconnect" ]; then
  if [ -s "$FAKE_NEBULA_DISCONNECT_FAILS" ]; then
    echo "nebula: error: $(tail -n +2 "$FAKE_NEBULA_DISCONNECT_FAILS")" >&2
    exit "$(head -n 1 "$FAKE_NEBULA_DISCONNECT_FAILS")"
  fi
  cat "$FAKE_NEBULA_CONNECTION"
elif [ "$1 $2 $3" = "github connection reconnect" ]; then
  case "$*" in
    *--key*) cat > "$FAKE_NEBULA_CONNECTION_CODE"; cat "$FAKE_NEBULA_CONNECTION" ;;
    *) cat "$FAKE_NEBULA_CONNECTION_START" ;;
  esac
elif [ "$1 $2" = "guests write" ]; then
  mkdir -p "$(dirname "$FAKE_NEBULA_GUESTS")"
  cat > "$FAKE_NEBULA_GUESTS"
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
    session_started: "2026-10-04T08:00:00.000000Z",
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

/** An estimate as nebula docker clean --dry-run gives it. */
export function estimate(fields: Partial<CleanEstimate> = {}): CleanEstimate {
  return {
    images: { count: 3, bytes: 1_234_000_000 },
    containers: { count: 2, bytes: 12_500 },
    build_cache: { count: 30, bytes: 512_000_000 },
    total: 1_746_012_500,
    ...fields,
  };
}

/** The bytes a clean freed, as nebula docker clean --json gives them. */
export function cleaned(fields: Partial<CleanResult> = {}): CleanResult {
  return { images: 1_500_000_000, containers: 12_500, build_cache: 512_000_000, freed: 2_012_012_500, ...fields };
}

/** A volume as nebula volume list --json gives it. */
export function volume(fields: Partial<Volume> = {}): Volume {
  return {
    name: "shop_db",
    proto: "shop",
    size: 1_500_000_000,
    status: "used",
    containers: [{ name: "shop-db-1", state: "running" }],
    ...fields,
  };
}

/** A Pulsar as nebula pulsar list --json gives it. */
export function pulsar(fields: Partial<CliPulsar> = {}): CliPulsar {
  return {
    proto: "shop",
    name: "nightly",
    kind: "shell",
    command: "npm test",
    schedule: "*-*-* 03:00:00",
    modify: false,
    timeout: 30,
    enabled: true,
    next: "2026-10-03T01:00:00Z",
    ...fields,
  };
}

/** A Pulse as nebula pulse list --json gives it. */
export function pulse(fields: Partial<PulseSummary> = {}): PulseSummary {
  return {
    id: "shop.nightly.20261002T010000Z",
    proto: "shop",
    pulsar: "nightly",
    kind: "shell",
    status: "success",
    reason: null,
    started: "2026-10-02T03:00:00+02:00",
    duration: 42,
    exit_code: 0,
    turns: null,
    pull_request: null,
    clone: null,
    ...fields,
  };
}

/** A report as nebula pulse show --json gives it. */
export function report(fields: Partial<PulseReport> = {}): PulseReport {
  return { ...pulse(), output: "All 12 tests passed\n", ...fields };
}

/** A Skill as nebula skill list --json gives it. */
export function installedSkill(fields: Partial<InstalledSkill> = {}): InstalledSkill {
  return {
    level: "global",
    proto: null,
    name: "tdd",
    description: "Test-driven development, red-green-refactor.",
    status: "tracked",
    source: "mattpocock/skills",
    ref: null,
    path: "skills/tdd",
    commit: "3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49",
    installed: "2026-10-04T08:00:00Z",
    committed: null,
    latest: null,
    latest_error: null,
    ...fields,
  };
}

/** The configuration of Claude of a level, as nebula config show gives it: global by default. */
export function claudeConfig(fields: Partial<ClaudeConfig> = {}): ClaudeConfig {
  return {
    level: "global",
    proto: null,
    claude_md: { path: "/home/dev/.claude/CLAUDE.md", sha256: "none", text: "", committed: null },
    settings: {
      path: "/home/dev/.claude/settings.json",
      sha256: "1f3c9b2a8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a",
      text: '{\n  "permissions": {\n    "defaultMode": "auto"\n  }\n}\n',
      error: null,
      committed: null,
    },
    managed: { "permissions.defaultMode": "auto" },
    ...fields,
  };
}

/** The MCP servers of a level, as nebula config mcp show gives them: global by default, one server whose token is set. */
export function mcpConfig(fields: Partial<McpConfig> = {}): McpConfig {
  return {
    level: "global",
    proto: null,
    path: "/home/dev/.claude.json",
    sha256: "2b7e8f0c1d4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c",
    error: null,
    committed: null,
    servers: [
      {
        name: "linear",
        config: { type: "http", url: "https://mcp.linear.app/mcp", headers: { Authorization: "Bearer ${NEBULA_MCP_LINEAR}" } },
        variables: [{ name: "NEBULA_MCP_LINEAR", token: true, present: true }],
        missing: false,
      },
    ],
    tokens_file: "/home/dev/.config/nebula/mcp.env",
    ...fields,
  };
}

/** The marketplaces and plugins of a level, as nebula config plugin show gives them: global by default, a plugin whose Skill tdd is also copied. */
export function pluginConfig(fields: Partial<PluginConfig> = {}): PluginConfig {
  return {
    level: "global",
    proto: null,
    settings: "/home/dev/.claude/settings.json",
    committed: null,
    error: null,
    marketplaces: [{ name: "mattpocock", source: { source: "github", repo: "mattpocock/skills" }, repository: "mattpocock/skills", ref: null }],
    plugins: [
      {
        id: "mattpocock-skills@mattpocock",
        name: "mattpocock-skills",
        marketplace: "mattpocock",
        version: "1.3.0",
        available_version: "1.3.1",
        enabled: true,
        skills: ["grilling", "tdd"],
        duplicates: ["tdd"],
      },
    ],
    available: [],
    ...fields,
  };
}

/** The .env of a Proto, as nebula proto env show --json gives it: shop by default, two variables, one of them empty. */
export function protoEnv(fields: Partial<ProtoEnv> = {}): ProtoEnv {
  return {
    proto: "shop",
    path: "/home/dev/protos/shop/.env",
    sha256: "8c1f0a2b3d4e5f60718293a4b5c6d7e8f9012a3b4c5d6e7f8091a2b3c4d5e6f7",
    variables: [
      { name: "DATABASE_URL", empty: false },
      { name: "DEBUG", empty: true },
    ],
    changed: "2026-10-04T08:00:00Z",
    restart_needed: false,
    ...fields,
  };
}

/** A GitHub connection, as nebula github connection list --json gives it: acme, its App not installed yet. */
export function connection(fields: Partial<GithubConnection> = {}): GithubConnection {
  return {
    id: "3f2a9c1d0e8b",
    account: "acme",
    account_id: 41,
    kind: "organization",
    managed: false,
    state: "pending-install",
    level: "contribute",
    create_repositories: false,
    creation_refusal: null,
    app: { id: 777, slug: "nebula-acme-1a2b3c" },
    permissions: null,
    repository_selection: null,
    connected_at: "2026-11-23T12:00:01Z",
    read_at: null,
    error: null,
    protos: [],
    install_url: "https://github.com/apps/nebula-acme-1a2b3c/installations/new",
    manage_url: null,
    settings_url: "https://github.com/organizations/acme/settings/apps/nebula-acme-1a2b3c",
    permissions_url: "https://github.com/organizations/acme/settings/apps/nebula-acme-1a2b3c/permissions",
    delete_url: "https://github.com/organizations/acme/settings/apps/nebula-acme-1a2b3c/advanced",
    ...fields,
  };
}

/** The connection of the organization of the Protos, managed by Ansible. */
export function organizationConnection(): GithubConnection {
  return connection({ id: "organization", account: "my-protos", account_id: 40, managed: true, state: "active", level: null, app: { id: 123456, slug: null }, connected_at: null, install_url: null, settings_url: null, permissions_url: null, delete_url: null });
}

/** An account disconnected, as nebula github connection list --json gives it. */
export function disconnectedAccount(fields: Partial<DisconnectedAccount> = {}): DisconnectedAccount {
  return {
    id: "5d4c3b2a1908",
    account: "globex",
    account_id: 45,
    kind: "organization",
    level: "contribute",
    create_repositories: false,
    app: { id: 778, slug: "nebula-globex-1a2b3c" },
    disconnected_at: "2026-11-23T12:00:01Z",
    uninstalled: true,
    protos: ["shop"],
    settings_url: "https://github.com/organizations/globex/settings/apps/nebula-globex-1a2b3c",
    delete_url: "https://github.com/organizations/globex/settings/apps/nebula-globex-1a2b3c/advanced",
    ...fields,
  };
}

/** What nebula github connection start --json prints for acme. */
export function connectionStart(fields: Partial<ConnectionStart> = {}): ConnectionStart {
  return {
    id: "3f2a9c1d0e8b",
    account: "acme",
    kind: "organization",
    action: "https://github.com/organizations/acme/settings/apps/new",
    manifest: { name: "nebula-acme-1a2b3c", public: false, url: 'https://nebula.example.com/?a=1&b="<2>"' },
    expires_at: "2026-11-23T13:00:01Z",
    ...fields,
  };
}

/** The content of a Chart: one rectangle. */
export const CHART_CONTENT = `${JSON.stringify({ type: "excalidraw", version: 2, source: "nebula", elements: [{ id: "box", type: "rectangle" }], appState: {}, files: {} }, null, 2)}\n`;

/** A Chart in nebula chart list --json: architecture of shop, readable. */
export function chartSummary(fields: Partial<ChartSummary> = {}): ChartSummary {
  return {
    name: "architecture",
    sha256: "5e8b3c1a0f9d8e7c6b5a49382716051f4e3d2c1b0a99887766554433221100ff",
    size: CHART_CONTENT.length,
    status: "readable",
    error: null,
    line: null,
    ...fields,
  };
}

/** The Charts of shop, as nebula chart list --json gives them. */
export function chartList(charts: ChartSummary[] = [chartSummary()]): ChartList {
  return { proto: "shop", folder: "/home/dev/protos/shop/.nebula/charts", max_size: 5 * 2 ** 20, charts };
}

/** A readable Chart, as nebula chart show --json gives it. */
export function chart(fields: Partial<Chart> = {}): Chart {
  const { name, sha256, size } = chartSummary();
  return {
    proto: "shop",
    name,
    path: `/home/dev/protos/shop/.nebula/charts/${name}.excalidraw`,
    sha256,
    size,
    max_size: 5 * 2 ** 20,
    status: "readable",
    content: CHART_CONTENT,
    ...fields,
  };
}

/** The Blueprint of a Proto as nebula proto blueprint show --json gives it: one variable, one Preview, one Pulsar. */
export function protoBlueprint(fields: Partial<ProtoBlueprint> = {}): ProtoBlueprint {
  return {
    proto: "shop",
    path: "/home/dev/protos/shop/nebula.blueprint.yml",
    sha256: "2b7d1e0f9a8c7b6a5f4e3d2c1b0a99887766554433221100ffeeddccbbaa9988",
    check: {
      valid: true,
      version: 1,
      newer: false,
      errors: [],
      ignored: [],
      blueprint: {
        version: 1,
        env: [{ name: "DATABASE_URL", description: null, mode: "provide", default: null }],
        mcp_tokens: [],
        previews: [{ service: "web", port: 3000, subdomain: "shop" }],
        pulsars: [{ name: "nightly", kind: "shell", schedule: "*-*-* 03:00:00", command: "npm test" }],
        memory_max: null,
        privileged: null,
      },
    },
    unexported: [],
    ...fields,
  };
}

/** A source as nebula skill inspect --json gives it. */
export function skillSource(fields: Partial<SkillSource> = {}): SkillSource {
  return {
    source: "mattpocock/skills",
    ref: null,
    path: null,
    commit: "3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49",
    skills: [
      { name: "grill", description: "Grill the user about a plan.", path: "skills/grill", error: null },
      { name: "tdd", description: "Test-driven development, red-green-refactor.", path: "skills/tdd", error: null },
    ],
    ...fields,
  };
}

/** A repository of the organization, as nebula proto repositories --json lists it: installable by default. */
export function repository(fields: Partial<Repository> = {}): Repository {
  return {
    id: 1296269,
    name: "notes",
    account: "my-protos",
    connection: "organization",
    url: "https://github.com/my-protos/notes",
    description: "Notes",
    private: true,
    archived: false,
    default_branch: "main",
    status: "installable",
    reason: null,
    proto: null,
    install: null,
    ...fields,
  };
}

/** What nebula proto install --plan --json reads of a repository: a CLAUDE.md, a hook and an MCP server by default. */
export function installPlan(fields: Partial<InstallPlan> = {}): InstallPlan {
  return {
    proto: "notes",
    proto_error: null,
    proto_choice: false,
    repository: "my-protos/notes",
    account: "my-protos",
    url: "https://github.com/my-protos/notes",
    default_branch: "main",
    commit: "3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49",
    status: "installable",
    reason: null,
    installable: true,
    steps: [...INSTALL_STEPS],
    selection: { mcp_servers: [], blueprint: true, env: {}, mcp_tokens: {}, memory_max: true, previews: true, pulsars: [] },
    claude_md: { path: "CLAUDE.md", url: "https://github.com/my-protos/notes/blob/3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49/CLAUDE.md" },
    hooks: [{ file: ".claude/settings.json", event: "PostToolUse", matcher: "Edit", type: "command", command: "npm run lint" }],
    plugins: [],
    marketplaces: [],
    mcp_servers: [
      {
        name: "linear",
        config: { type: "http", url: "https://mcp.linear.app/mcp", headers: { Authorization: "Bearer ${NEBULA_MCP_LINEAR}" } },
        variables: ["NEBULA_MCP_LINEAR"],
        error: null,
      },
    ],
    skills: [],
    errors: [],
    blueprint: {
      path: "nebula.blueprint.yml",
      url: "https://github.com/my-protos/notes/blob/3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49/nebula.blueprint.yml",
      check: {
        valid: true,
        version: 1,
        newer: false,
        errors: [],
        ignored: [],
        blueprint: {
          version: 1,
          env: [
            { name: "DATABASE_URL", description: null, mode: "provide", default: null },
            { name: "SECRET_KEY", description: null, mode: "generate", default: null },
          ],
          mcp_tokens: [{ name: "NEBULA_MCP_LINEAR", description: "A key of Linear" }],
          previews: [],
          pulsars: [],
          memory_max: null,
          privileged: null,
        },
      },
    },
    mcp_tokens: [{ name: "NEBULA_MCP_LINEAR", description: "A key of Linear", servers: ["linear"], global: false }],
    previews: [],
    domain: "example.com",
    memory_max: null,
    memory_max_error: null,
    ...fields,
  };
}

/** The result of nebula proto install --accept --json: every step done by default. */
export function installResult(fields: Partial<InstallResult> = {}): InstallResult {
  return {
    proto: "notes",
    repository: "my-protos/notes",
    commit: "3f2a9c1d0e8b7a6f5e4d3c2b1a0f9e8d7c6b5a49",
    complete: true,
    steps: INSTALL_STEPS.map((name) => ({ name, status: "done", message: `${name} done`, error: null })),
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
    clean: join(directory, "clean.json"),
    cleaned: join(directory, "cleaned.json"),
    volumes: join(directory, "volumes.json"),
    pulsars: join(directory, "pulsars.json"),
    pulses: join(directory, "pulses.json"),
    report: join(directory, "report.json"),
    skills: join(directory, "skills.json"),
    skillSource: join(directory, "skill-source.json"),
    config: join(directory, "config.json"),
    configWritten: join(directory, "config-written"),
    mcp: join(directory, "mcp.json"),
    mcpWritten: join(directory, "mcp-written"),
    plugins: join(directory, "plugins.json"),
    env: join(directory, "env.json"),
    envValue: join(directory, "env-value.json"),
    envWritten: join(directory, "env-written"),
    repositories: join(directory, "repositories.json"),
    plan: join(directory, "plan.json"),
    install: join(directory, "install.json"),
    installWritten: join(directory, "install-written"),
    installIncomplete: join(directory, "install-incomplete"),
    progress: join(directory, "progress.json"),
    check: join(directory, "check.json"),
    checkWritten: join(directory, "check-written"),
    blueprint: join(directory, "blueprint.json"),
    blueprintWritten: join(directory, "blueprint-written"),
    charts: join(directory, "charts.json"),
    chart: join(directory, "chart.json"),
    chartUnreadable: join(directory, "chart-unreadable"),
    chartWritten: join(directory, "chart-written"),
    connections: join(directory, "connections.json"),
    created: join(directory, "created.json"),
    connectionStart: join(directory, "connection-start.json"),
    connection: join(directory, "connection.json"),
    connectionCode: join(directory, "connection-code"),
    disconnectFails: join(directory, "disconnect-fails"),
    fails: join(directory, "fails"),
    failsStatus: join(directory, "fails-status"),
    rawFails: join(directory, "raw-fails"),
    delay: join(directory, "delay"),
    logs: join(directory, "logs"),
    logsPid: join(directory, "logs.pid"),
    logsEnd: join(directory, "logs-end"),
  };
  for (const file of [files.log, files.fails, files.rawFails, files.delay, files.logs, files.logsPid, files.logsEnd]) writeFileSync(file, "");
  process.env.PATH = `${bin}${delimiter}${process.env.PATH}`;
  process.env.FAKE_NEBULA_LOG = files.log;
  process.env.FAKE_NEBULA_PROTOS = files.protos;
  process.env.FAKE_NEBULA_PROPOSAL = files.proposal;
  process.env.FAKE_NEBULA_CLEAN = files.clean;
  process.env.FAKE_NEBULA_CLEANED = files.cleaned;
  process.env.FAKE_NEBULA_VOLUMES = files.volumes;
  process.env.FAKE_NEBULA_PULSARS = files.pulsars;
  process.env.FAKE_NEBULA_PULSES = files.pulses;
  process.env.FAKE_NEBULA_REPORT = files.report;
  process.env.FAKE_NEBULA_SKILLS = files.skills;
  process.env.FAKE_NEBULA_SKILL_SOURCE = files.skillSource;
  process.env.FAKE_NEBULA_CONFIG = files.config;
  process.env.FAKE_NEBULA_CONFIG_WRITTEN = files.configWritten;
  process.env.FAKE_NEBULA_MCP = files.mcp;
  process.env.FAKE_NEBULA_MCP_WRITTEN = files.mcpWritten;
  process.env.FAKE_NEBULA_PLUGINS = files.plugins;
  process.env.FAKE_NEBULA_ENV = files.env;
  process.env.FAKE_NEBULA_ENV_VALUE = files.envValue;
  process.env.FAKE_NEBULA_ENV_WRITTEN = files.envWritten;
  process.env.FAKE_NEBULA_REPOSITORIES = files.repositories;
  process.env.FAKE_NEBULA_PLAN = files.plan;
  process.env.FAKE_NEBULA_INSTALL = files.install;
  process.env.FAKE_NEBULA_INSTALL_WRITTEN = files.installWritten;
  process.env.FAKE_NEBULA_INSTALL_INCOMPLETE = files.installIncomplete;
  process.env.FAKE_NEBULA_PROGRESS = files.progress;
  process.env.FAKE_NEBULA_CHECK = files.check;
  process.env.FAKE_NEBULA_CHECK_WRITTEN = files.checkWritten;
  process.env.FAKE_NEBULA_BLUEPRINT = files.blueprint;
  process.env.FAKE_NEBULA_BLUEPRINT_WRITTEN = files.blueprintWritten;
  process.env.FAKE_NEBULA_CHARTS = files.charts;
  process.env.FAKE_NEBULA_CHART = files.chart;
  process.env.FAKE_NEBULA_CHART_UNREADABLE = files.chartUnreadable;
  process.env.FAKE_NEBULA_CHART_WRITTEN = files.chartWritten;
  process.env.FAKE_NEBULA_CREATED = files.created;
  process.env.FAKE_NEBULA_CONNECTIONS = files.connections;
  process.env.FAKE_NEBULA_CONNECTION_START = files.connectionStart;
  process.env.FAKE_NEBULA_CONNECTION = files.connection;
  process.env.FAKE_NEBULA_CONNECTION_CODE = files.connectionCode;
  process.env.FAKE_NEBULA_DISCONNECT_FAILS = files.disconnectFails;
  process.env.FAKE_NEBULA_FAILS = files.fails;
  process.env.FAKE_NEBULA_FAILS_STATUS = files.failsStatus;
  process.env.FAKE_NEBULA_RAW_FAILS = files.rawFails;
  process.env.FAKE_NEBULA_DELAY = files.delay;
  process.env.FAKE_NEBULA_LOGS = files.logs;
  process.env.FAKE_NEBULA_LOGS_PID = files.logsPid;
  process.env.FAKE_NEBULA_LOGS_END = files.logsEnd;

  let protos = [proto()];
  let nursery: { session: string; session_started?: string | null } | undefined = {
    session: "active",
    session_started: "2026-10-04T08:00:00.000000Z",
  };
  const writeProtos = () => writeFileSync(files.protos, JSON.stringify({ protos, nursery }));

  const fake = {
    setProtos(next: CliProto[]) {
      protos = next;
      writeProtos();
    },
    /** The state of the session of the Nursery; undefined for a CLI older than it, which omits it. */
    setNursery(session: string | undefined, started: string | null = null) {
      nursery = session === undefined ? undefined : { session, session_started: started };
      writeProtos();
    },
    setProposal(proposal: PreviewProposal) {
      writeFileSync(files.proposal, JSON.stringify(proposal));
    },
    /** What docker clean --dry-run prints: its JSON, or any text. */
    setEstimate(estimate: CleanEstimate | string) {
      writeFileSync(files.clean, typeof estimate === "string" ? estimate : JSON.stringify(estimate));
    },
    /** What docker clean --json prints once it cleaned: its JSON, or any text. */
    setCleaned(result: CleanResult | string) {
      writeFileSync(files.cleaned, typeof result === "string" ? result : JSON.stringify(result));
    },
    setVolumes(volumes: Volume[]) {
      writeFileSync(files.volumes, JSON.stringify({ volumes }));
    },
    /** What pulsar list --json prints: the Pulsars, and whether all are paused. */
    setPulsars(pulsars: CliPulsar[], paused = false) {
      writeFileSync(files.pulsars, JSON.stringify({ pulsars, paused }));
    },
    /** What pulse list --json prints, whatever its arguments: newest first, as the CLI orders them. */
    setPulses(pulses: PulseSummary[]) {
      writeFileSync(files.pulses, JSON.stringify({ pulses }));
    },
    /** What pulse show --json prints: a report, or any text. */
    setReport(report: PulseReport | string) {
      writeFileSync(files.report, typeof report === "string" ? report : JSON.stringify(report));
    },
    /** What skill list --json prints. */
    setSkills(skills: InstalledSkill[]) {
      writeFileSync(files.skills, JSON.stringify({ skills }));
    },
    /** What skill inspect --json prints. */
    setSkillSource(source: SkillSource) {
      writeFileSync(files.skillSource, JSON.stringify(source));
    },
    /** What config show prints. */
    setConfig(config: ClaudeConfig) {
      writeFileSync(files.config, JSON.stringify(config));
    },
    /** What the last config write read on its input; null before any. */
    configWritten(): string | null {
      try {
        return readFileSync(files.configWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What config mcp show prints. */
    setMcp(config: McpConfig) {
      writeFileSync(files.mcp, JSON.stringify(config));
    },
    /** What config plugin show prints. */
    setPlugins(config: PluginConfig) {
      writeFileSync(files.plugins, JSON.stringify(config));
    },
    /** What the last config mcp set read on its input; null before any. */
    mcpWritten(): string | null {
      try {
        return readFileSync(files.mcpWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What proto env show prints. */
    setEnv(env: ProtoEnv) {
      writeFileSync(files.env, JSON.stringify(env));
    },
    /** What proto env reveal prints, whatever the variable. */
    setEnvValue(name: string, value: string) {
      writeFileSync(files.envValue, JSON.stringify({ name, value }));
    },
    /** What the last proto env set read on its input; null before any. */
    envWritten(): string | null {
      try {
        return readFileSync(files.envWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What proto repositories --json prints. */
    setRepositories(repositories: Repository[], connections: RepositoryAccount[] = []) {
      writeFileSync(files.repositories, JSON.stringify({ organization: "my-protos", connections, repositories }));
    },
    /** What proto install --plan --json prints. */
    setPlan(plan: InstallPlan) {
      writeFileSync(files.plan, JSON.stringify(plan));
    },
    /** What proto install --accept --json prints, and the message of a step that failed ("" when complete). */
    setInstall(result: InstallResult, incomplete = "") {
      writeFileSync(files.install, JSON.stringify(result));
      writeFileSync(files.installIncomplete, incomplete);
    },
    /** What proto install --progress --json prints: the installation as saved, or null. */
    setProgress(result: InstallResult | null) {
      writeFileSync(files.progress, JSON.stringify(result));
    },
    /** What proto install --check --json prints. */
    setCheck(check: SelectionCheck) {
      writeFileSync(files.check, JSON.stringify(check));
    },
    /** What the last proto install --check read on its input; null before any. */
    checkWritten(): string | null {
      try {
        return readFileSync(files.checkWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What the last proto install --accept read on its input; null before any. */
    installWritten(): string | null {
      try {
        return readFileSync(files.installWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What proto blueprint show prints. */
    setBlueprint(blueprint: ProtoBlueprint) {
      writeFileSync(files.blueprint, JSON.stringify(blueprint));
    },
    /** What the last proto blueprint declare --mode=default read on its input, its default; null before any. */
    blueprintWritten(): string | null {
      try {
        return readFileSync(files.blueprintWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** What chart list prints. */
    setCharts(list: ChartList) {
      writeFileSync(files.charts, JSON.stringify(list));
    },
    /** What chart show prints: a Chart, or the JSON of an unreadable one with the message it fails with (exit status 8). */
    setChart(shown: Chart | (Omit<ChartSummary, "status"> & { status: "unreadable" }), unreadable = "") {
      writeFileSync(files.chart, JSON.stringify(shown));
      writeFileSync(files.chartUnreadable, unreadable);
    },
    /** What proto create --json prints. */
    setCreated(created: CreatedProto) {
      writeFileSync(files.created, JSON.stringify(created));
    },
    /** What github connection list and refresh print. */
    setConnections(connections: GithubConnection[], disconnected?: DisconnectedAccount[]) {
      writeFileSync(files.connections, JSON.stringify({ connections, disconnected }));
    },
    /** What github connection start prints. */
    setConnectionStart(start: ConnectionStart) {
      writeFileSync(files.connectionStart, JSON.stringify(start));
    },
    /** What github connection complete, disconnect and reconnect --key print. */
    setConnection(done: GithubConnection | Disconnection) {
      writeFileSync(files.connection, JSON.stringify(done));
    },
    /** What github connection disconnect, alone, fails with, and its exit status; "" for a success. */
    setDisconnectFailure(message: string, status: number) {
      writeFileSync(files.disconnectFails, message === "" ? "" : `${status}\n${message}\n`);
    },
    /** What the last github connection complete, or reconnect --key, read on its input; null before any. */
    connectionCode(): string | null {
      try {
        return readFileSync(files.connectionCode, "utf8");
      } catch {
        return null;
      }
    },
    /** What the last chart write read on its input; null before any. */
    chartWritten(): string | null {
      try {
        return readFileSync(files.chartWritten, "utf8");
      } catch {
        return null;
      }
    },
    /** The message the CLI fails with from now on, and its exit status; "" to make it answer again. */
    setFailure(message: string, status = 1) {
      writeFileSync(files.fails, message);
      writeFileSync(files.failsStatus, String(status));
    },
    /** What the CLI writes on its error output as it fails from now on, as is; "" to make it answer again. */
    setRawFailure(stderr: string) {
      writeFileSync(files.rawFails, stderr);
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
  fake.setEstimate(estimate());
  fake.setCleaned(cleaned());
  fake.setVolumes([volume()]);
  fake.setPulsars([pulsar()]);
  fake.setPulses([pulse()]);
  fake.setReport(report());
  fake.setFailure("");
  fake.setSkills([installedSkill()]);
  fake.setSkillSource(skillSource());
  fake.setConfig(claudeConfig());
  fake.setMcp(mcpConfig());
  fake.setPlugins(pluginConfig());
  fake.setEnv(protoEnv());
  fake.setEnvValue("DATABASE_URL", "postgres://app@db/app");
  fake.setRepositories([repository()]);
  fake.setConnections([organizationConnection()]);
  fake.setConnectionStart(connectionStart());
  fake.setConnection(connection());
  fake.setPlan(installPlan());
  fake.setInstall(installResult());
  fake.setProgress(null);
  fake.setCheck({ proto: "notes", proto_error: null, previews: [], memory_max_error: null });
  fake.setBlueprint(protoBlueprint());
  fake.setCharts(chartList());
  fake.setChart(chart());
  return fake;
}
