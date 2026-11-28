import { createHash } from "node:crypto";
import { getConnInfo } from "@hono/node-server/conninfo";
import { serveStatic } from "@hono/node-server/serve-static";
import { type Context, Hono, type MiddlewareHandler } from "hono";
import { deleteCookie, getCookie, setCookie } from "hono/cookie";
import { secureHeaders } from "hono/secure-headers";
import { streamSSE } from "hono/streaming";
import {
  ALL_GUESTS,
  ACTIVITY_ACTIONS,
  ACTIVITY_MAX_PAGE,
  ACTIVITY_ORDERS,
  ACTIVITY_ORIGINS,
  ACTIVITY_RESULTS,
  ALL_PULSARS,
  type ActionTarget,
  actionKey,
  CODE_SERVER_ACTIONS,
  DOCKER_DISK,
  GITHUB_CONNECTIONS,
  GLOBAL_CONFIG,
  GLOBAL_SKILLS,
  OBSERVATORY_ORIGIN_OPTION,
  PROTO_ACTIONS,
  PULSAR_ACTIONS,
  PULSARS_SWITCH,
  SESSION_ACTIONS,
  skillUpdateAction,
} from "../shared/activity.ts";
import type { Account, AvailableVersion, BaseParts, RecoveryKitStatus } from "../shared/account.ts";
import { changesSomething, CSRF_HEADER } from "../shared/csrf.ts";
import { type CleanEstimate, type CleanResult, type CleanView, type DiskUse, LAST_CLEANS, type Volume } from "../shared/docker.ts";
import { readHistoryQuery } from "../shared/metrics.ts";
import { MIN_PROTO_MEMORY, PRIVILEGE_VERBS, type PreviewProposal } from "../shared/protos.ts";
import type { PulsarField, PulsarList, PulseList, PulseReport } from "../shared/pulsars.ts";
import { SKILL_MODIFIED_STATUS, type SkillList, type SkillSource } from "../shared/skills.ts";
import { type ClaudeConfig, CONFIG_FILES, configAction, EXPECTED_DIGEST, FILE_CHANGED_STATUS, SHA256_DIGEST } from "../shared/claude-config.ts";
import { MCP_NAME, type McpConfig } from "../shared/mcp.ts";
import { ENV_NAME, GENERATED_LENGTH, isEnvValue, type ProtoEnv } from "../shared/env.ts";
import { type Chart, CHART_NAME, CHART_TOO_LARGE_STATUS, CHART_UNREADABLE_STATUS, type ChartList, emptyChart } from "../shared/charts.ts";
import { BLUEPRINT_DESCRIPTION_MAX, BLUEPRINT_ENV_MODES, type ProtoBlueprint } from "../shared/blueprint.ts";
import { marketplaceLabel, PLUGIN_VERBS, type PluginConfig, type PluginVerb } from "../shared/plugins.ts";
import { type GuestsView, normalizeEmail } from "../shared/guests.ts";
import { CONNECT_PAGE, CONNECTION_KINDS, CONNECTION_LEVELS, type ConnectionStart, type CreatedProto, type Disconnection, type GithubConnection, type GithubConnections, NOT_UNINSTALLED_STATUS, RETURN_VALUE } from "../shared/github.ts";
import { connectPage, connectPolicy } from "./github.ts";
import { FULL_NAME, INSTALL_INCOMPLETE_STATUS, INSTALL_STEPS, type InstallPlan, type InstallResult, type RepositoryList, type SelectionCheck } from "../shared/repositories.ts";
import { type ActivityPageQuery, type ActivityStore, parseCursor } from "./activity.ts";
import {
  checkEmail,
  checkProtos,
  distinct,
  expiryOf,
  extend,
  GUESTS_CHANGED_STATUS,
  GuestRefusal,
  type GuestsChange,
  type GuestsOptions,
  invite,
  readGuests,
  remove,
  requireMfa,
  setProtos,
  updateGuests,
} from "./guests.ts";
import { isRecord } from "./guests-state.ts";
import { followLogs } from "./logs.ts";
import { type Metrics, readDisk } from "./metrics.ts";
import { cliFailure, NebulaError, runNebula } from "./nebula.ts";
import { verifyPassword } from "./password.ts";
import { createProtoFeed, readProtos } from "./protos.ts";
import { protoPulses, pulseHistory, pulsarField, pulsarOptions, withLastPulses, withRecentPulses } from "./pulsars.ts";
import { sameToken, SESSION_LIFETIME_MS, type Session, type Store } from "./store.ts";

// __Host-: the browser only keeps it when Secure, for the whole site and this host only.
const SESSION_COOKIE = "__Host-observatory_session";
const MAX_FAILURES = 5;
const FAILURE_WINDOW_MS = 15 * 60 * 1000;
/** How long a GitHub connection waits for GitHub to come back, as its code (ADR 0035). */
const GITHUB_START_MS = 60 * 60 * 1000;
/** How long a private key its owner pastes may be: one of GitHub has less than 2000 characters. */
const MAX_KEY_LENGTH = 10_000;
const WRONG_REPOSITORY = "Give the repository as <account>/<repository>.";
/** How old the state of the GitHub connections may be before a list of them has it read again on GitHub. */
const GITHUB_REFRESH_MS = 5 * 60 * 1000;
const CHART_NAME_ERROR = "Give the name of a Chart: 1 to 63 lowercase letters, digits and dashes, starting and ending with a letter or a digit.";

export interface AppOptions {
  store: Store;
  /** The journal of the actions, Activity: each one, succeeded or failed, kept 90 days. */
  activity: ActivityStore;
  /** scrypt digest of the password (ADR 0017). */
  passwordDigest: string;
  now?: () => number;
  /**
   * The address the connection comes from, never a header: Traefik for every Device, or a process of
   * the server that reaches the Observatory directly. No container of a Proto reaches it (ADR 0024).
   */
  remoteAddress?: (c: Context) => string;
  /** The built interface (dist/public): served for every route but /api. */
  publicDir?: string;
  /** The nebula CLI: found in the PATH by default. */
  cli?: string;
  /** code-server, https://code.<domain>: each Proto links to its own, https://code.<domain>/<proto>/, opened on its folder. */
  codeServerUrl: string;
  /** The metrics of the server and of each Proto, sampled once a minute: live and as history. */
  metrics: Metrics;
  /** How often the state of the Protos is read while a Device listens to it. */
  protosIntervalMs?: number;
  /** How often a live stream checks that its session is still valid, and keeps the connection alive. */
  heartbeatMs?: number;
  /**
   * The time zone of Nebula, an IANA name such as Europe/Paris, in which the Pulsars run: that of the
   * server by default (base role, nebula_timezone).
   */
  timezone?: string;
  /** The Guests (ADR 0020): their state file, and the sync that applies it in Cloudflare Access. */
  guests?: GuestsOptions;
  /** Reads the disk of the server, before and after a clean of Docker: the root filesystem by default, as the metrics. */
  disk?: () => Promise<DiskUse>;
  /** GitHub, the only site the page of a GitHub connection posts to; "" for this server itself, in the demo mode. */
  githubUrl?: string;
  /** How long a return of GitHub, whose code is worth one use, waits for an action under way on the connections. */
  githubReturnWaitMs?: number;
  /** The installed version of Nebula (ADR 0040), read at each request; none by default. */
  version?: () => string | null;
  /**
   * The version sudo nebula update would propose, as the Forge noted it, read at each request with the version
   * installed; none by default. The Observatory only says it: no route updates Nebula (ADR 0040).
   */
  available?: (installed: string | null) => AvailableVersion | null;
  /** The Recovery Kit against the configuration, as the Forge noted them (#253), read at each request; none by default. */
  recoveryKit?: () => RecoveryKitStatus | null;
  /**
   * Whether the backups and the alerts are set up, as the Forge noted it, read at each request; unknown by default. The
   * Inbox reminds those that are not: the owner sets them up over SSH, with sudo nebula configure (ADR 0038).
   */
  base?: () => BaseParts | null;
}

/** What an action runs on, out of the Protos, their Pulsars and their Charts. */
const BUSY_NAMES: Record<string, string> = {
  [DOCKER_DISK]: "the disk of Docker",
  [ALL_PULSARS]: "all the Pulsars",
  [ALL_GUESTS]: "the Guests",
  [GITHUB_CONNECTIONS]: "the GitHub connections",
  [GLOBAL_SKILLS]: "the global Skills",
  [GLOBAL_CONFIG]: "the global configuration of Claude",
};

/** How often an action that waits for another looks whether it ended. */
const BUSY_POLL_MS = 50;

/** A return of GitHub whose state is not one this session waits for. */
class ReturnRefusal extends Error {}

type Env = { Variables: { session: Session; ended: boolean } };

export function createApp({
  store,
  activity,
  passwordDigest,
  now = Date.now,
  remoteAddress = connectionAddress,
  publicDir,
  cli = "nebula",
  codeServerUrl,
  metrics,
  protosIntervalMs = 5000,
  heartbeatMs = 25000,
  timezone = Intl.DateTimeFormat().resolvedOptions().timeZone,
  guests,
  disk = () => readDisk("/"),
  githubUrl = "https://github.com",
  githubReturnWaitMs = 30_000,
  version,
  available,
  recoveryKit,
  base,
}: AppOptions) {
  const app = new Hono<Env>();
  const protos = () => readProtos(cli, codeServerUrl, () => store.configChanges());
  const protoFeed = createProtoFeed(protos, protosIntervalMs);
  // The Protos an action runs on: a second one waits for it to end (spec #42, no double launch).
  const busy = new Set<string>();

  const pageHeaders = { xFrameOptions: "DENY", referrerPolicy: "no-referrer" };
  const connectHeaders = secureHeaders({ ...pageHeaders, contentSecurityPolicy: connectPolicy(githubUrl) });
  const interfaceHeaders = secureHeaders({
    ...pageHeaders,
    contentSecurityPolicy: {
      defaultSrc: ["'self'"],
      scriptSrc: ["'self'"],
      styleSrc: ["'self'", "'unsafe-inline'"],
      // Excalidraw reads an image inserted in a Chart from a blob: URL, to scale it down before keeping it.
      imgSrc: ["'self'", "data:", "blob:"],
      connectSrc: ["'self'"],
      frameAncestors: ["'none'"],
      baseUri: ["'none'"],
      formAction: ["'self'"],
    },
  });
  // Every document but the page a GitHub connection starts from, which has its own policy: no other posts to GitHub.
  app.use((c, next) => (c.req.path.startsWith(CONNECT_PAGE) ? connectHeaders(c, next) : interfaceHeaders(c, next)));

  const api = new Hono<Env>();

  api.onError((error, c) => {
    // The CLI failed: its own message, in English, tells why.
    if (error instanceof NebulaError) return c.json({ error: error.message }, 502);
    console.error(error);
    return c.json({ error: "Internal error." }, 500);
  });

  // A request that changes something must come from the Observatory itself: a browser sends the
  // Origin of the page on these requests, and another site cannot forge it.
  api.use(async (c, next) => {
    const origin = c.req.header("Origin");
    if (changesSomething(c.req.method) && origin !== undefined) {
      let host: string | null = null;
      try {
        host = new URL(origin).host;
      } catch {
        // An Origin of "null" (sandboxed frame, privacy redirect) is no URL: refused.
      }
      if (host !== c.req.header("Host")) return c.json({ error: "Cross-site request refused." }, 403);
    }
    await next();
  });

  /**
   * Checks the password of the body: the answer that refuses it, or null when it is right. A wrong one counts, per
   * address, with every other, at the login and wherever the password is typed again: a Preview that reaches the
   * Observatory directly only blocks itself, never the Devices, which all come through Traefik.
   */
  async function refusedPassword(c: Context, wrong: 401 | 403) {
    const body = (await c.req.json().catch(() => null)) as { password?: unknown } | null;
    if (typeof body?.password !== "string" || body.password.length === 0) {
      return c.json({ error: "Type the password." }, 400);
    }
    const address = remoteAddress(c);
    const time = now();
    const failures = store.failuresSince(address, time - FAILURE_WINDOW_MS);
    if (failures.length >= MAX_FAILURES) {
      const retryAfter = Math.ceil((failures[failures.length - MAX_FAILURES]! + FAILURE_WINDOW_MS - time) / 1000);
      c.header("Retry-After", String(Math.max(retryAfter, 1)));
      return c.json({ error: `Too many failed attempts. Try again in ${Math.ceil(retryAfter / 60)} minutes.` }, 429);
    }
    // Counted before the check, which takes time: attempts made at the same time are counted too.
    store.recordFailure(address, time);
    if (!(await verifyPassword(body.password, passwordDigest))) {
      return c.json({ error: "Wrong password." }, wrong);
    }
    store.clearFailures(address);
    return null;
  }

  api.post("/login", async (c) => {
    const refused = await refusedPassword(c, 401);
    if (refused) return refused;
    const { token, csrfToken } = store.createSession(now());
    setSessionCookie(c, token);
    return c.json({ csrfToken });
  });

  // Everything else needs a session, and a request that changes something its CSRF token.
  api.use(async (c, next) => {
    const token = getCookie(c, SESSION_COOKIE);
    const session = token ? store.touchSession(token, now()) : null;
    if (!session) return c.json({ error: "Not logged in." }, 401);
    if (changesSomething(c.req.method) && !sameToken(c.req.header(CSRF_HEADER) ?? "", session.csrfToken)) {
      return c.json({ error: "Missing or wrong CSRF token." }, 403);
    }
    c.set("session", session);
    await next();
    // Sliding: every request keeps the session for SESSION_LIFETIME_MS more, unless it ended it.
    if (!c.get("ended")) setSessionCookie(c, token!);
  });

  api.get("/session", (c) => c.json({ csrfToken: c.get("session").csrfToken, timezone }));

  // The account of the owner, for the page Account and the sidebar: their email, already known for the
  // Guests (nebula_email), and nothing else. null where the Guests are not set up. With it, the version of
  // Nebula installed, and the one sudo nebula update would propose (ADR 0040).
  api.get("/account", (c) => {
    const installed = version?.() ?? null;
    return c.json({
      email: guests?.ownerEmail ?? null,
      version: installed,
      available: available?.(installed) ?? null,
      recoveryKit: recoveryKit?.() ?? null,
      base: base?.() ?? null,
    } satisfies Account);
  });

  api.post("/logout", (c) => {
    store.deleteSession(c.get("session").id);
    return endSession(c);
  });

  // Ends the sessions of every Device: a lost phone is logged out.
  api.post("/logout-all", (c) => {
    store.deleteAllSessions();
    return endSession(c);
  });

  api.get("/protos", async (c) => c.json(await protos()));

  // Creates a Proto as nebula proto create does: its repository on GitHub, its folder, the trust of
  // Claude and its session, started. The CLI alone judges the name: its refusal shows as is. Its repository is in the
  // organization of the Protos, or in the connected account given (ADR 0035), which the CLI alone judges too; the answer
  // then warns when the access to it is missing, the Proto created all the same.
  api.post("/protos", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { name?: unknown; account?: unknown; local?: unknown } | null;
    if (typeof body?.name !== "string" || body.name === "") {
      return c.json({ error: "Give the name of the Proto." }, 400);
    }
    const { name, account = null, local = false } = body;
    if (account !== null && (typeof account !== "string" || account === "")) {
      return c.json({ error: "Give the account of GitHub the Proto is created in, or none." }, 400);
    }
    if (typeof local !== "boolean" || (local && account !== null)) {
      return c.json({ error: "Say whether the Proto is local, without a repository on GitHub, or the account it is created in." }, 400);
    }
    const what: ActionTarget = { action: "create", proto: name, service: null };
    // Local: a git repository of its own, without GitHub, the only Proto there is while the organization of the Protos is not
    // connected (ADR 0038). Without an account, the CLI refuses a repository on GitHub then, and says why.
    if (local) return act(c, what, ["proto", "create", "--local", "--", name]);
    if (account === null) return act(c, what, ["proto", "create", "--", name]);
    return perform(
      c,
      what,
      async () => ({ warning: (await readJson<CreatedProto>(["proto", "create", "--json", `--account=${account}`, "--", name])).access_error }),
      nebulaFailure,
    );
  });

  // Deletes a Proto, once its name is typed again: a mistaken tap deletes nothing. Its volumes go
  // only when ticked; its repository on GitHub always stays.
  api.post("/protos/:name/delete", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { confirm?: unknown; volumes?: unknown } | null;
    if (body?.confirm !== proto) {
      return c.json({ error: `Type the name of the Proto, ${proto}, to delete it.` }, 400);
    }
    if (typeof body.volumes !== "boolean") {
      return c.json({ error: "Say whether to erase the volumes of the Proto." }, 400);
    }
    return body.volumes
      ? act(c, { action: "delete-with-volumes", proto, service: null }, ["proto", "delete", "--volumes", "--", proto])
      : act(c, { action: "delete", proto, service: null }, ["proto", "delete", "--", proto]);
  });

  // The state of the Protos, live: sent at once, then at each change.
  api.get("/protos/events", (c) =>
    liveStream(c, (send) => protoFeed.subscribe((message) => send(message.event, message.data))),
  );

  // The actions on the containers of a Proto. Like every action, through the nebula CLI only: after
  // "--", a name is never read as an option of the CLI. Those that launch the compose file of the Proto
  // pass the guard of the CLI, which leaves its refusal to the Activity of the Observatory (OBSERVATORY_ORIGIN_OPTION).
  for (const action of PROTO_ACTIONS) {
    api.post(`/protos/:name/${action}`, (c) => {
      const proto = c.req.param("name");
      const origin = action === "stop" ? [] : [OBSERVATORY_ORIGIN_OPTION];
      return act(c, { action, proto, service: null }, ["proto", action, ...origin, "--", proto]);
    });
  }

  api.post("/protos/:name/services/:service/restart", (c) => {
    const { name: proto, service } = c.req.param();
    return act(c, { action: "restart", proto, service }, ["proto", "restart", OBSERVATORY_ORIGIN_OPTION, "--", proto, service]);
  });

  // The actions on the Claude session of a Proto, or of the Nursery (NURSERY): the CLI never stops
  // the Nursery, and its refusal is written in Activity like any failure.
  for (const action of SESSION_ACTIONS) {
    api.post(`/sessions/:name/${action}`, (c) => {
      const proto = c.req.param("name");
      return act(c, { action: `session-${action}`, proto, service: null }, ["session", action, "--", proto]);
    });
  }

  // The code-server of a Proto, in a container of its own (ADR 0031): started on demand, then opened by the Device at
  // its address; it stops itself once idle, or when asked. Each start and stop is written in Activity.
  for (const action of CODE_SERVER_ACTIONS) {
    api.post(`/protos/:name/code-server/${action.slice("code-server-".length)}`, (c) => {
      const proto = c.req.param("name");
      return act(c, { action, proto, service: null }, ["code-server", action.slice("code-server-".length), "--", proto]);
    });
  }
  // The ceiling of memory of a Proto, its enclosure and its containers together (ADR 0032): its own, in bytes, or the
  // default one of every Proto again (null). The CLI checks it against the memory of the server.
  api.post("/protos/:name/memory-limit", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { memory?: unknown } | null;
    const memory = body?.memory;
    if (memory !== null && !(typeof memory === "number" && Number.isSafeInteger(memory) && memory >= MIN_PROTO_MEMORY)) {
      return c.json({ error: `Give a ceiling of ${MIN_PROTO_MEMORY / 2 ** 20} MiB at least, in bytes, or null for the default one.` }, 400);
    }
    const choice = memory === null ? ["--default"] : [`--memory=${memory}`];
    return act(c, { action: "memory-limit", proto, service: null }, ["proto", "limit", OBSERVATORY_ORIGIN_OPTION, ...choice, "--", proto]);
  });

  // What the owner decides of a Privileged Proto (ADR 0030): approve or refuse its request, make it one without a
  // request, revoke it. Each needs the password typed again, besides the session: a Device left unlocked, or a session
  // taken, never lifts the restrictions of a Proto. A wrong password answers 403, never 401, which would log out.
  for (const verb of PRIVILEGE_VERBS) {
    api.post(`/protos/:name/privileged/${verb}`, async (c) => {
      const refused = await refusedPassword(c, 403);
      if (refused) return refused;
      const proto = c.req.param("name");
      // The reason of the request it decides on, for Activity: read as the Protos are listed, never from the Device.
      const reason = verb === "approve" || verb === "deny" ? await requestReason(proto) : undefined;
      return act(c, { action: `privileged-${verb}`, proto, service: null, ...(reason ? { reason } : {}) }, [
        "privileged",
        verb,
        OBSERVATORY_ORIGIN_OPTION,
        "--",
        proto,
      ]);
    });
  }

  // The variables of a Proto, its .env, as the CLI reads them: their names, never a value. Reading is no action.
  api.get("/protos/:name/env", async (c) => {
    const proto = c.req.param("name");
    return c.json({ env: await readJson<ProtoEnv>(["proto", "env", "show", "--json", "--", proto]) });
  });

  // The value of one variable, asked for by its name alone: never kept, nor written in Activity, nor cached.
  api.post("/protos/:name/env/:variable/reveal", async (c) => {
    const { name: proto, variable } = c.req.param();
    if (!ENV_NAME.test(variable)) return c.json({ error: "Give the name of a variable: letters, digits and _." }, 400);
    const { value } = await readJson<{ value: string }>(["proto", "env", "reveal", "--json", "--", proto, variable]);
    c.header("Cache-Control", "no-store");
    return c.json({ value });
  });

  // Sets a variable to the value of the body, given to the CLI on its input, never as an argument; generates a random
  // one, which the CLI never prints; or removes it. Only if the .env is still the one read (expect, its SHA-256): the
  // CLI refuses it otherwise (changed in the answer), as when the session changed it meanwhile. Activity notes the name
  // of the variable, never its value. Its containers read it once recreated: the CLI tells it, never restarted here.
  api.post("/protos/:name/env/:variable", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { value?: unknown; expect?: unknown } | null;
    if (typeof body?.value !== "string" || !isEnvValue(body.value)) {
      return c.json({ error: "Give the value of the variable, on one line." }, 400);
    }
    return changeEnv(c, "env-set", body, [], body.value);
  });

  api.post("/protos/:name/env/:variable/generate", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { length?: unknown; expect?: unknown } | null;
    const length = body?.length ?? GENERATED_LENGTH.default;
    if (!(typeof length === "number" && Number.isInteger(length) && length >= GENERATED_LENGTH.min && length <= GENERATED_LENGTH.max)) {
      return c.json({ error: `Give a length between ${GENERATED_LENGTH.min} and ${GENERATED_LENGTH.max} characters.` }, 400);
    }
    return changeEnv(c, "env-generate", body, [`--length=${length}`]);
  });

  api.post("/protos/:name/env/:variable/remove", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { expect?: unknown } | null;
    return changeEnv(c, "env-remove", body, []);
  });

  /** Runs nebula proto env set, generate or remove on the variable of the route, once the body is checked. */
  function changeEnv(c: Context<Env>, action: "env-set" | "env-generate" | "env-remove", body: { expect?: unknown } | null, options: string[], value?: string) {
    const { name: proto, variable } = c.req.param() as { name: string; variable: string };
    if (!ENV_NAME.test(variable)) return c.json({ error: "Give the name of a variable: letters, digits and _, not starting with a digit." }, 400);
    if (typeof body?.expect !== "string" || !EXPECTED_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the .env it changes." }, 400);
    }
    const verb = action.slice("env-".length);
    const args = ["proto", "env", verb, OBSERVATORY_ORIGIN_OPTION, `--expect=${body.expect}`, ...options, "--", proto, variable];
    return perform(
      c,
      { action, proto, service: null, variable },
      async () => {
        await runNebula(cli, args, value);
        return {};
      },
      changedFailure,
    );
  }

  // The Charts of a Proto (ADR 0034), as the CLI reads them, never the folder itself. Reading is no action.
  api.get("/protos/:name/charts", async (c) => {
    const proto = c.req.param("name");
    return c.json({ charts: await readJson<ChartList>(["chart", "list", "--json", "--", proto]) });
  });

  // A Chart and its SHA-256, for expect. An unreadable one is refused (unreadable in the answer, with its line when
  // known): never opened, nor written.
  api.get("/protos/:name/charts/:chart", async (c) => {
    const { name: proto, chart } = c.req.param();
    if (!CHART_NAME.test(chart)) return c.json({ error: CHART_NAME_ERROR }, 400);
    try {
      return c.json({ chart: await readJson<Chart>(["chart", "show", "--json", "--", proto, chart]) });
    } catch (error) {
      const known = chartFailure(error);
      if (known === null) throw error;
      return c.json({ error: (error as Error).message, ...known.body }, known.status);
    }
  });

  // Creates a Chart, empty unless the body gives its content, refused when its name is taken: written in Activity.
  api.post("/protos/:name/charts", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { name?: unknown; content?: unknown } | null;
    if (typeof body?.name !== "string" || !CHART_NAME.test(body.name)) return c.json({ error: CHART_NAME_ERROR }, 400);
    if (body.content !== undefined && typeof body.content !== "string") return c.json({ error: "Give the content of the Chart as text." }, 400);
    const chart = body.name;
    const content = body.content ?? emptyChart();
    return perform(
      c,
      { action: "chart-create", proto, service: null, chart },
      async () => {
        await runNebula(cli, chartWriteArgs(proto, chart, "none"), content);
        return { sha256: digestOf(content) };
      },
      chartFailure,
    );
  });

  // Saves a Chart, only if it is still the one read (expect, its SHA-256): the CLI refuses it otherwise (changed in the
  // answer), as when its session changed it meanwhile, refuses an unreadable one (unreadable) and one above the ceiling
  // of the Charts (tooLarge), nothing written: the editor keeps the drawing. An ordinary save is no entry of Activity,
  // git keeps its trace: a refused one is. Gives the SHA-256 of what it wrote.
  api.post("/protos/:name/charts/:chart", async (c) => {
    const { name: proto, chart } = c.req.param();
    if (!CHART_NAME.test(chart)) return c.json({ error: CHART_NAME_ERROR }, 400);
    const body = (await c.req.json().catch(() => null)) as { content?: unknown; expect?: unknown } | null;
    if (typeof body?.content !== "string") return c.json({ error: "Give the content of the Chart as text." }, 400);
    if (typeof body.expect !== "string" || !SHA256_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the Chart it replaces." }, 400);
    }
    const { content, expect } = body;
    const what: ActionTarget = { action: "chart-write", proto, service: null, chart };
    return exclusively(c, what, async () => {
      const at = now();
      try {
        await runNebula(cli, chartWriteArgs(proto, chart, expect), content);
        return c.json({ sha256: digestOf(content) });
      } catch (error) {
        const known = chartFailure(error);
        if (known === null) throw error;
        const message = (error as Error).message;
        const entry = activity.record({ at, ...what, result: "failed", error: message });
        return c.json({ error: message, ...known.body, entry }, known.status);
      }
    });
  });

  // Renames a Chart, its file, only if it is still the one read (expect): refused when its new name is taken, never
  // replaced. Written in Activity, with its new name.
  api.post("/protos/:name/charts/:chart/rename", async (c) => {
    const { name: proto, chart } = c.req.param();
    if (!CHART_NAME.test(chart)) return c.json({ error: CHART_NAME_ERROR }, 400);
    const body = (await c.req.json().catch(() => null)) as { name?: unknown; expect?: unknown } | null;
    if (typeof body?.name !== "string" || !CHART_NAME.test(body.name)) return c.json({ error: CHART_NAME_ERROR }, 400);
    if (body.name === chart) return c.json({ error: "Give the Chart another name." }, 400);
    if (typeof body.expect !== "string" || !SHA256_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the Chart it renames." }, 400);
    }
    const renamed = body.name;
    const expect = body.expect;
    return perform(
      c,
      { action: "chart-rename", proto, service: null, chart, renamed },
      async () => {
        await runNebula(cli, ["chart", "rename", OBSERVATORY_ORIGIN_OPTION, `--expect=${expect}`, "--", proto, chart, renamed]);
        return {};
      },
      changedFailure,
    );
  });

  // Removes a Chart from the folder of its Proto, only if it is still the one read (expect), without a commit: git keeps
  // it in its history once committed. Written in Activity.
  api.post("/protos/:name/charts/:chart/remove", async (c) => {
    const { name: proto, chart } = c.req.param();
    if (!CHART_NAME.test(chart)) return c.json({ error: CHART_NAME_ERROR }, 400);
    const body = (await c.req.json().catch(() => null)) as { expect?: unknown } | null;
    if (typeof body?.expect !== "string" || !SHA256_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the Chart it removes." }, 400);
    }
    const expect = body.expect;
    return perform(
      c,
      { action: "chart-remove", proto, service: null, chart },
      async () => {
        await runNebula(cli, ["chart", "remove", OBSERVATORY_ORIGIN_OPTION, `--expect=${expect}`, "--", proto, chart]);
        return {};
      },
      changedFailure,
    );
  });

  /** The arguments of nebula chart write, its content given on its input, never as an argument. */
  function chartWriteArgs(proto: string, chart: string, expect: string) {
    return ["chart", "write", OBSERVATORY_ORIGIN_OPTION, `--expect=${expect}`, "--", proto, chart];
  }

  /**
   * How a failure of the CLI on a Chart is answered: changed when it changed since read, unreadable with its line,
   * tooLarge when it weighs more than the ceiling of the Charts.
   */
  function chartFailure(error: unknown) {
    if (!(error instanceof NebulaError)) return null;
    if (error.status === FILE_CHANGED_STATUS) return { status: 502 as const, body: { changed: true } };
    if (error.status === CHART_UNREADABLE_STATUS) {
      let line: number | null = null;
      try {
        line = (JSON.parse(error.output) as { line?: number | null }).line ?? null;
      } catch {
        // A write prints no JSON: the message tells the line.
      }
      return { status: 502 as const, body: { unreadable: true, line } };
    }
    if (error.status === CHART_TOO_LARGE_STATUS) return { status: 502 as const, body: { tooLarge: true } };
    return { status: 502 as const, body: {} };
  }

  // The repositories of the organization of the Protos and of the connected accounts, and whether each can be installed as
  // a Proto (spec #174, ADR 0035): read on the API of GitHub by the CLI, never what they hold. It only reads: Activity does
  // not list it.
  api.get("/repositories", async (c) => c.json(await readJson<RepositoryList>(["proto", "repositories", "--json"])));

  /** The option of the CLI that names the repository of an installation; null for what names none. */
  function repositoryOption(repository: unknown): string[] | null {
    if (repository === undefined) return [];
    return typeof repository === "string" && FULL_NAME.test(repository) ? [`--repository=${repository}`] : null;
  }

  // Below, :name is that of the Proto. The repository is <account>/<repository>, that of its name in the organization of
  // the Protos when not given: in a connected account, the name is chosen on the review screen.
  // What installing a repository would bring, read by the CLI in a throwaway clone: the review screen shows it.
  api.get("/repositories/:name/plan", async (c) => {
    const name = c.req.param("name");
    const repository = repositoryOption(c.req.query("repository"));
    if (!repository) return c.json({ error: WRONG_REPOSITORY }, 400);
    return c.json({ plan: await readJson<InstallPlan>(["proto", "install", "--plan", "--json", ...repository, "--", name]) });
  });

  // The installation of a repository as saved after each step (nebula proto install --progress): the review screen
  // follows it while it runs, step by step. Read on the server alone, never on GitHub; null before the folder of the
  // Proto exists, or without an installation. It only reads.
  api.get("/repositories/:name/install", async (c) => {
    const name = c.req.param("name");
    return c.json({ install: await readJson<InstallResult | null>(["proto", "install", "--progress", "--json", "--", name]) });
  });

  // The name of the Proto, the subdomains and the ceiling of memory the review screen gives, checked by the CLI against
  // the state of Nebula as they change, before the installation: only these keys are sent, never a value of the
  // selection. It only reads.
  api.post("/repositories/:name/check", async (c) => {
    const name = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { selection?: unknown } | null;
    const selection = body?.selection ?? {};
    if (!isRecord(selection)) return c.json({ error: "Give the selection as a JSON object." }, 400);
    const checked = Object.fromEntries(Object.entries(selection).filter(([key]) => key === "previews" || key === "memory_max"));
    const args = ["proto", "install", "--check", "--json", "--", name];
    const output = await runNebula(cli, args, JSON.stringify(checked));
    try {
      return c.json({ check: JSON.parse(output) as SelectionCheck });
    } catch {
      throw cliFailure(cli, args, "", `it printed no JSON: ${output.slice(0, 200)}`);
    }
  });

  // Installs a repository as a Proto with the selection of the review screen, or runs a failed step again, then those that
  // waited for it. Each needs the password typed again, as what the repository brings runs in the enclosure of the new
  // Proto. The CLI writes each step in Activity itself, with the origin blueprint: the Observatory writes nothing more.
  api.post("/repositories/:name/install", (c) => installRepository(c, false));
  api.post("/repositories/:name/install/retry", (c) => installRepository(c, true));

  async function installRepository(c: Context<Env>, retry: boolean) {
    const refused = await refusedPassword(c, 403);
    if (refused) return refused;
    const name = c.req.param("name")!;
    const body = (await c.req.json().catch(() => null)) as { selection?: unknown; step?: unknown; repository?: unknown } | null;
    const selection = body?.selection ?? {};
    if (!isRecord(selection)) return c.json({ error: "Give the selection as a JSON object." }, 400);
    const step = body?.step;
    if (retry && !(typeof step === "string" && (INSTALL_STEPS as readonly string[]).includes(step))) {
      return c.json({ error: `Give the step to run again: ${INSTALL_STEPS.join(", ")}.` }, 400);
    }
    const repository = repositoryOption(retry ? undefined : body?.repository);
    if (!repository) return c.json({ error: WRONG_REPOSITORY }, 400);
    const args = ["proto", "install", "--accept", "--json", ...repository, ...(retry ? [`--retry=${step as string}`] : []), "--", name];
    // One action at a time on a Proto, its installation included; not through perform, which would write in Activity
    // what the CLI writes already, step by step.
    return exclusively(c, { action: "install-clone", proto: name, service: null }, async () => {
      try {
        const output = await runNebula(cli, args, JSON.stringify(selection));
        try {
          return c.json({ result: JSON.parse(output) as InstallResult });
        } catch {
          throw cliFailure(cli, args, "", `it printed no JSON: ${output.slice(0, 200)}`);
        }
      } catch (error) {
        // A step failed: the result says which, and the Proto is created; the message tells how to run it again.
        if (error instanceof NebulaError && error.status === INSTALL_INCOMPLETE_STATUS) {
          let result: InstallResult | null = null;
          try {
            result = JSON.parse(error.output) as InstallResult;
          } catch {
            // No result printed: the failure is told as any other.
          }
          if (result) return c.json({ result, error: error.message });
        }
        throw error;
      }
    });
  }

  // The Blueprint of a Proto (ADR 0033), its nebula.blueprint.yml, as the CLI reads and checks it. Reading is no action.
  api.get("/protos/:name/blueprint", async (c) => {
    const proto = c.req.param("name");
    return c.json({ blueprint: await readJson<ProtoBlueprint>(["proto", "blueprint", "show", "--json", "--", proto]) });
  });

  // Writes the Blueprint of a Proto from its state: its Previews, its Pulsars, the names of its variables and MCP tokens,
  // its ceiling of memory; never a value, never committed. Only over the Blueprint as it was read (expect, its SHA-256):
  // the CLI refuses it otherwise (changed in the answer), as when the session wrote it meanwhile.
  api.post("/protos/:name/blueprint/export", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { expect?: unknown } | null;
    if (typeof body?.expect !== "string" || !EXPECTED_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the Blueprint it replaces, or none." }, 400);
    }
    const args = ["proto", "blueprint", "export", OBSERVATORY_ORIGIN_OPTION, `--expect=${body.expect}`, "--", proto];
    return perform(
      c,
      { action: "blueprint-export", proto, service: null },
      async () => {
        await runNebula(cli, args);
        return {};
      },
      changedFailure,
    );
  });

  // Declares a variable in the Blueprint of a Proto with its mode (to provide, generated, or a default), or, without a
  // variable (fromEnv), the names of the variables of its .env it does not declare yet; creates it without one. A
  // default is written only when marked as no secret (notSecret), as the Blueprint is committed by its author; it goes to
  // the CLI on its input, never as an argument, and never to Activity, which notes the name of the variable alone. Only
  // over the Blueprint as it was read (expect): the CLI refuses it otherwise (changed in the answer). Never committed.
  api.post("/protos/:name/blueprint/declare", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as Record<string, unknown> | null;
    if (typeof body?.expect !== "string" || !EXPECTED_DIGEST.test(body.expect)) {
      return c.json({ error: "Give the SHA-256 of the Blueprint it changes, or none." }, 400);
    }
    const args = ["proto", "blueprint", "declare", OBSERVATORY_ORIGIN_OPTION, `--expect=${body.expect}`];
    let variable: string | undefined;
    let input: string | undefined;
    if (body.fromEnv === true) {
      if (body.variable !== undefined) return c.json({ error: "Give a variable to declare, or fromEnv, not both." }, 400);
      args.push("--from-env", "--", proto);
    } else {
      if (typeof body.variable !== "string" || !ENV_NAME.test(body.variable)) {
        return c.json({ error: "Give the name of a variable: letters, digits and _, not starting with a digit." }, 400);
      }
      variable = body.variable;
      const mode = body.mode ?? "provide";
      if (!(BLUEPRINT_ENV_MODES as readonly unknown[]).includes(mode)) {
        return c.json({ error: `Give the mode of the variable: ${BLUEPRINT_ENV_MODES.join(", ")}.` }, 400);
      }
      args.push(`--mode=${mode as string}`);
      if (mode === "default") {
        if (body.notSecret !== true) {
          return c.json({ error: "A default is written in the Blueprint, which is committed: mark it as no secret first." }, 400);
        }
        if (typeof body.default !== "string" || !isEnvValue(body.default)) return c.json({ error: "Give the default, on one line." }, 400);
        args.push("--not-secret");
        input = body.default;
      } else if (body.default !== undefined || body.notSecret !== undefined) {
        return c.json({ error: "Only the mode default takes a default." }, 400);
      }
      if (body.description !== undefined) {
        if (typeof body.description !== "string" || body.description.includes("\0") || body.description.length > BLUEPRINT_DESCRIPTION_MAX) {
          return c.json({ error: `Give a description of ${BLUEPRINT_DESCRIPTION_MAX} characters at most.` }, 400);
        }
        if (body.description.trim()) args.push(`--description=${body.description}`);
      }
      args.push("--", proto, variable);
    }
    return perform(
      c,
      { action: "blueprint-declare", proto, service: null, ...(variable === undefined ? {} : { variable }) },
      async () => {
        await runNebula(cli, args, input);
        return {};
      },
      changedFailure,
    );
  });

  // The subdomain and the port nebula proto expose proposes for a service: the form of a Preview
  // starts from them. It only reads, so it is no action, and Activity does not list it.
  api.get("/protos/:name/services/:service/preview", async (c) => {
    const { name: proto, service } = c.req.param();
    const proposal = await readJson<PreviewProposal>(["proto", "expose", "--propose", "--", proto, service]);
    return c.json({ proposal });
  });

  // Exposes a service as a Preview, on the subdomain and the port of the form, never asking: the CLI
  // checks both, by its own rules (reserved or taken subdomain, override not made by nebula).
  api.post("/protos/:name/services/:service/expose", async (c) => {
    const { name: proto, service } = c.req.param();
    const body = (await c.req.json().catch(() => null)) as { subdomain?: unknown; port?: unknown } | null;
    if (typeof body?.subdomain !== "string" || !Number.isInteger(body.port)) {
      return c.json({ error: "Give the subdomain and the port of the Preview." }, 400);
    }
    // With "=": a subdomain that starts with a dash stays a value, which the CLI refuses as a name.
    return act(c, { action: "expose", proto, service }, [
      "proto",
      "expose",
      "--no-input",
      OBSERVATORY_ORIGIN_OPTION,
      `--subdomain=${body.subdomain}`,
      `--port=${body.port}`,
      "--",
      proto,
      service,
    ]);
  });

  api.post("/protos/:name/services/:service/unexpose", (c) => {
    const { name: proto, service } = c.req.param();
    return act(c, { action: "unexpose", proto, service }, ["proto", "unexpose", OBSERVATORY_ORIGIN_OPTION, "--", proto, service]);
  });

  // The logs of a service, live: its last lines, then the new ones, until the page closes. Each page
  // has its own follow on the server, stopped with it.
  api.get("/protos/:name/services/:service/logs/events", (c) => {
    const { name: proto, service } = c.req.param();
    return liveStream(c, (send, end) =>
      followLogs(cli, proto, service, (message) => {
        send(message.event, message.data);
        if (message.event !== "lines") end();
      }),
    );
  });

  /** The disk of the server, or null when it cannot be read: the page then shows the clean without it. */
  async function diskOrNull(): Promise<DiskUse | null> {
    try {
      return await disk();
    } catch (error) {
      console.error("Cannot read the disk of the server:", error);
      return null;
    }
  }

  // The space a clean of Docker would free, the disk now and the last cleans with the bytes each freed: shown before
  // a clean is confirmed. It only reads.
  api.get("/docker/clean", async (c) => {
    const [estimate, used] = await Promise.all([readJson<CleanEstimate>(["docker", "clean", "--dry-run"]), diskOrNull()]);
    // Asked of the journal itself, so that a clean older than its newest page is still found.
    const cleans = activity.page(now(), { order: "newest", after: null, limit: LAST_CLEANS, action: "docker-clean", result: "succeeded" }).entries;
    return c.json({ estimate, disk: used, cleans } satisfies CleanView);
  });

  // Removes the images no container uses, the stopped containers and the build cache; never a volume. Activity keeps
  // the bytes Docker says it freed, and the answer gives them with the disk after the clean.
  api.post("/docker/clean", (c) => {
    const what: ActionTarget = { action: "docker-clean", proto: null, service: null };
    return perform(
      c,
      what,
      async () => {
        const args = ["docker", "clean", "--json"];
        const output = await runNebula(cli, args);
        let freed: number;
        try {
          freed = (JSON.parse(output) as CleanResult).freed;
        } catch {
          throw cliFailure(cli, args, "", `it printed no JSON: ${output.slice(0, 200)}`);
        }
        // Written in its entry once Docker said it: perform records what after the step.
        if (Number.isFinite(freed) && freed >= 0) what.freed = freed;
        return { freed: what.freed ?? null, disk: await diskOrNull() };
      },
      (error) => (error instanceof NebulaError ? { status: 502, body: {} } : null),
    );
  });

  api.get("/volumes", async (c) => {
    const { volumes } = await readJson<{ volumes: Volume[] }>(["volume", "list", "--json"]);
    return c.json({ volumes });
  });

  // Deletes a volume once its name is typed again; the CLI refuses while a running container uses it.
  api.post("/volumes/:name/delete", async (c) => {
    const volume = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { confirm?: unknown } | null;
    if (body?.confirm !== volume) {
      return c.json({ error: `Type the name of the volume, ${volume}, to delete it.` }, 400);
    }
    return act(c, { action: "volume-delete", proto: null, service: null, volumes: [volume] }, ["volume", "delete", "--", volume]);
  });

  // Purges the orphan volumes the Device was shown, and only them: the CLI deletes none if one of
  // them is no longer an orphan.
  api.post("/volumes/prune", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { volumes?: unknown } | null;
    const volumes = body?.volumes;
    if (!Array.isArray(volumes) || volumes.length === 0 || !volumes.every((name) => typeof name === "string" && name !== "")) {
      return c.json({ error: "Give the orphan volumes to purge." }, 400);
    }
    const names = volumes as string[];
    return act(c, { action: "volume-prune", proto: null, service: null, volumes: names }, ["volume", "prune", "--", ...names]);
  });

  // The Pulsars of a Proto, each with its last Pulse, and whether all are paused. They only read:
  // Activity does not list them, nor the Pulses, which the timers run.
  api.get("/protos/:name/pulsars", async (c) => {
    const proto = c.req.param("name");
    const [listed, { pulses }] = await Promise.all([
      readJson<PulsarList>(["pulsar", "list", "--json", "--", proto]),
      readJson<PulseList>(["pulse", "list", "--json", "--", proto]),
    ]);
    return c.json(withLastPulses(listed, pulses));
  });

  // The Pulsars of every Proto, each with its last Pulse and its recent ones, and whether all are
  // paused: what the Inbox reads to tell a Pulsar that keeps failing. Read only, as above.
  api.get("/pulsars", async (c) => {
    const [listed, { pulses }] = await Promise.all([
      readJson<PulsarList>(["pulsar", "list", "--json"]),
      readJson<PulseList>(["pulse", "list", "--json"]),
    ]);
    return c.json(withRecentPulses(listed, pulses));
  });

  // The Pulses of every Proto counted by period, passed and failed: the Pulses of the sky, by hour over
  // 12 hours by default, by half hour over 24 for its matrix (?range=24h&step=30m). Read only.
  api.get("/pulses/history", async (c) => {
    const query = readHistoryQuery(c.req.query("range") ?? "12h", c.req.query("step") ?? "1h", "12h");
    if ("error" in query) return c.json({ error: query.error }, 400);
    // A step is always asked above (1h by default): this only tells the type so.
    const { range, step } = query;
    if (step === null) return c.json({ error: "Give the step of the history." }, 400);
    const { pulses } = await readJson<PulseList>(["pulse", "list", "--json"]);
    return c.json(pulseHistory(pulses, range, step, now()));
  });

  // The Pulses of a Proto over the last 90 days, of all its Pulsars, newest first: the history of the
  // tab Pulsars of its page, from what nebula pulse list already gives. Read only.
  api.get("/protos/:name/pulses", async (c) => {
    const { pulses } = await readJson<PulseList>(["pulse", "list", "--json", "--", c.req.param("name")]);
    return c.json(protoPulses(pulses, now()));
  });

  // The Pulses of a Pulsar, newest first, kept 90 days.
  api.get("/protos/:name/pulsars/:pulsar/pulses", async (c) => {
    const { name: proto, pulsar } = c.req.param();
    return c.json(await readJson<PulseList>(["pulse", "list", "--json", "--", proto, pulsar]));
  });

  // The report of a Pulse, its output or the final message of Claude included.
  api.get("/pulses/:id", async (c) => {
    const pulse = await readJson<PulseReport>(["pulse", "show", "--json", "--", c.req.param("id")]);
    return c.json({ pulse });
  });

  // Creates a Pulsar on a Proto, and its timer. The CLI judges each value: its refusal comes back on
  // the field of the form it is about.
  api.post("/protos/:name/pulsars", async (c) => {
    const proto = c.req.param("name");
    const body: unknown = await c.req.json().catch(() => null);
    const checked = pulsarOptions(body, true);
    if (!("options" in checked)) return c.json(checked, 400);
    const pulsar = (body as { name: string }).name;
    const args = ["pulsar", "create", ...checked.options, "--", proto, pulsar];
    return act(c, { action: "pulsar-create", proto, service: null, pulsar }, args, pulsarField);
  });

  // Changes what the form gives of a Pulsar, checked by the CLI as at its creation, and its timer.
  api.post("/protos/:name/pulsars/:pulsar/edit", async (c) => {
    const { name: proto, pulsar } = c.req.param();
    const checked = pulsarOptions(await c.req.json().catch(() => null), false);
    if (!("options" in checked)) return c.json(checked, 400);
    const args = ["pulsar", "edit", ...checked.options, "--", proto, pulsar];
    return act(c, { action: "pulsar-edit", proto, service: null, pulsar }, args, pulsarField);
  });

  // Pauses, resumes or deletes a Pulsar, or starts a Pulse of it now ("Run now"): the CLI starts its
  // service as its timer does, and the Pulse waits its turn among those of the Proto.
  for (const action of PULSAR_ACTIONS) {
    api.post(`/protos/:name/pulsars/:pulsar/${action}`, (c) => {
      const { name: proto, pulsar } = c.req.param();
      return act(c, { action: `pulsar-${action}`, proto, service: null, pulsar }, ["pulsar", action, "--", proto, pulsar]);
    });
  }

  // The global switch: while all the Pulsars are paused, each Pulse their timers start is skipped.
  for (const action of PULSARS_SWITCH) {
    api.post(`/pulsars/${action}`, (c) =>
      act(c, { action: `pulsars-${action}`, proto: null, service: null }, ["pulsar", action]),
    );
  }

  // The Guests (ADR 0020), as their state file holds them. Each action below writes that file, then
  // starts the sync, which alone talks to Cloudflare Access: none of them waits for Cloudflare.
  for (const path of ["/guests", "/guests/*", "/protos/:name/sharing"]) {
    api.use(path, async (c, next) => {
      if (!guests) return c.json({ error: "The Guests are not set up on this Nebula." }, 404);
      await next();
    });
  }

  api.get("/guests", (c) => c.json(guestsView()));

  // Invites an email on some Protos, for a length counted from now.
  api.post("/guests", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { email?: unknown; protos?: unknown; length?: unknown } | null;
    if (typeof body?.email !== "string" || !isNames(body.protos) || !isRecord(body.length)) {
      return c.json({ error: "Give the email of the Guest, its Protos and the length of its access." }, 400);
    }
    const { email, length } = body as { email: string; length: unknown };
    const chosen = distinct(body.protos);
    const guest = normalizeEmail(email);
    return actOnGuests(c, { action: "guest-invite", proto: null, service: null, guest, protos: chosen }, async () => {
      const valid = checkEmail(email, guests!.ownerEmail);
      const expiresAt = expiryOf(length, now(), timezone);
      return invite(valid, checkProtos(chosen, await protoNames(), true), expiresAt);
    });
  });

  // Extends the access of a Guest, expired or not: the length counts from now.
  api.post("/guests/:email/extend", async (c) => {
    const guest = normalizeEmail(c.req.param("email"));
    const body = (await c.req.json().catch(() => null)) as { length?: unknown } | null;
    if (!isRecord(body?.length)) return c.json({ error: "Give the length of the access." }, 400);
    return actOnGuests(c, { action: "guest-extend", proto: null, service: null, guest }, async () =>
      extend(guest, expiryOf(body.length, now(), timezone)),
    );
  });

  // Gives a Guest exactly these Protos, none included: it loses the others at the next sync.
  api.post("/guests/:email/protos", async (c) => {
    const guest = normalizeEmail(c.req.param("email"));
    const body = (await c.req.json().catch(() => null)) as { protos?: unknown } | null;
    if (!isNames(body?.protos)) return c.json({ error: "Give the Protos of the Guest." }, 400);
    const chosen = distinct(body.protos);
    return actOnGuests(c, { action: "guest-protos", proto: null, service: null, guest, protos: chosen }, async () =>
      setProtos(guest, checkProtos(chosen, await protoNames(), false)),
    );
  });

  // Removes a Guest: the sync takes it out of Access, ends its sessions and frees its seat.
  api.post("/guests/:email/remove", (c) => {
    const guest = normalizeEmail(c.req.param("email"));
    return actOnGuests(c, { action: "guest-remove", proto: null, service: null, guest }, async () => remove(guest));
  });

  // The setting "Require MFA of the Guests" of a Proto: its Guests then pass the second factor too.
  api.post("/protos/:name/sharing", async (c) => {
    const proto = c.req.param("name");
    const body = (await c.req.json().catch(() => null)) as { requireMfa?: unknown } | null;
    if (typeof body?.requireMfa !== "boolean") return c.json({ error: "Say whether the Guests of the Proto need MFA." }, 400);
    const required = body.requireMfa;
    return actOnGuests(c, { action: required ? "sharing-mfa-on" : "sharing-mfa-off", proto, service: null }, async () => {
      checkProtos([proto], await protoNames(), true);
      return requireMfa(proto, required);
    });
  });

  // The Configurations (ADR 0021): the Skills of Claude Code, global or of a Proto. The CLI alone clones the
  // sources, copies the Skills and keeps what Nebula knows of them; reading them is no action.
  // With ?check=1, the CLI reads the current commit of each source on GitHub: on demand only, never
  // by a timer, to tell the Skills that have a newer one.
  api.get("/configurations/global/skills", async (c) =>
    c.json({ skills: (await readJson<SkillList>(["skill", "list", "--global", ...checkFlag(c), "--json"])).skills }),
  );

  // The Skills of a repository of GitHub, or of a folder of it, read at its current commit: the list
  // to tick before installing. Nothing is installed.
  api.get("/configurations/skills/inspect", async (c) => {
    const address = c.req.query("address")?.trim();
    if (!address) return c.json({ error: "Give the address of a repository of GitHub." }, 400);
    return c.json({ source: await readJson<SkillSource>(["skill", "inspect", "--json", "--", address]) });
  });

  // Copies the ticked Skills of a source into the global Skills, frozen at its current commit: every
  // session sees them at once, the Nursery and the Pulsars included.
  api.post("/configurations/global/skills", async (c) => {
    const install = await skillsToInstall(c);
    if (!("address" in install)) return install;
    const { address, skills } = install;
    // With "=", a name that starts with a dash stays a value, which the CLI refuses as a name.
    return act(c, { action: "skill-add", proto: null, service: null, skills, source: address }, [
      "skill",
      "add",
      "--global",
      ...skills.map((skill) => `--skill=${skill}`),
      "--",
      address,
    ]);
  });

  api.post("/configurations/global/skills/:name/remove", (c) => {
    const skill = c.req.param("name");
    return act(c, { action: "skill-remove", proto: null, service: null, skills: [skill] }, ["skill", "remove", "--global", "--", skill]);
  });

  // The Skills of a Proto: in its repository, never committed by the CLI, which tells whether each is.
  // With "=", a Proto that starts with a dash stays a value, which the CLI refuses as a name. Their
  // actions run one at a time with the others on the Proto.
  api.get("/configurations/protos/:name/skills", async (c) =>
    c.json({ skills: (await readJson<SkillList>(["skill", "list", `--proto=${c.req.param("name")}`, ...checkFlag(c), "--json"])).skills }),
  );

  api.post("/configurations/protos/:name/skills", async (c) => {
    const proto = c.req.param("name");
    const install = await skillsToInstall(c);
    if (!("address" in install)) return install;
    const { address, skills } = install;
    return act(c, { action: "skill-add", proto, service: null, skills, source: address }, [
      "skill",
      "add",
      `--proto=${proto}`,
      ...skills.map((skill) => `--skill=${skill}`),
      "--",
      address,
    ]);
  });

  api.post("/configurations/protos/:name/skills/:skill/remove", (c) => {
    const { name: proto, skill } = c.req.param();
    return act(c, { action: "skill-remove", proto, service: null, skills: [skill] }, ["skill", "remove", `--proto=${proto}`, "--", skill]);
  });

  // Updates a Skill, global or of a Proto, at the current commit of its source, or every Skill of the
  // level from a source. The CLI refuses a Skill modified in place since installed (modified in the
  // answer), unless the owner confirmed to overwrite it (force: skill-overwrite in Activity).
  for (const level of ["/configurations/global/skills", "/configurations/protos/:name/skills"]) {
    api.post(`${level}/update`, async (c) => {
      const body = (await c.req.json().catch(() => null)) as { source?: unknown; force?: unknown } | null;
      if (typeof body?.source !== "string" || body.source.trim() === "" || !isForceValue(body.force)) {
        return c.json({ error: "Give the source of the Skills to update." }, 400);
      }
      const source = body.source.trim();
      return updateSkills(c, { source }, body.force === true, [`--source=${source}`]);
    });

    api.post(`${level}/:skill/update`, async (c) => {
      const body = (await c.req.json().catch(() => null)) as { force?: unknown } | null;
      if (!isForceValue(body?.force)) return c.json({ error: "Say whether to overwrite the changes made in place." }, 400);
      const skill = c.req.param("skill");
      return updateSkills(c, { skills: [skill] }, body?.force === true, ["--", skill]);
    });
  }

  // The configuration of Claude (ADR 0021), global or of a Proto: its CLAUDE.md and its settings.json, as
  // the CLI reads them, each with its SHA-256. Reading is no action. With "=", a Proto that starts with a
  // dash stays a value, which the CLI refuses as a name.
  api.get("/configurations/global/claude", async (c) => c.json({ config: await readJson<ClaudeConfig>(["config", "show", "--global"]) }));

  api.get("/configurations/protos/:name/claude", async (c) =>
    c.json({ config: await readJson<ClaudeConfig>(["config", "show", `--proto=${c.req.param("name")}`]) }),
  );

  // Replaces a file of the configuration with the text of the editor, only if it is still the one read
  // (expect, its SHA-256): the CLI refuses it otherwise (changed in the answer), as when Claude or a
  // hand changed it meanwhile. The CLI checks the settings, and never changes what Ansible enforces.
  // Each session it concerns reads it once restarted: noted, never restarted from here.
  for (const level of ["/configurations/global/claude", "/configurations/protos/:name/claude"]) {
    for (const file of CONFIG_FILES) {
      api.post(`${level}/${file}`, async (c) => {
        const body = (await c.req.json().catch(() => null)) as { text?: unknown; expect?: unknown } | null;
        if (typeof body?.text !== "string" || typeof body.expect !== "string" || !EXPECTED_DIGEST.test(body.expect)) {
          return c.json({ error: "Give the text of the file and the SHA-256 of the file it replaces." }, 400);
        }
        const proto = c.req.param("name") ?? null;
        const action = configAction(file);
        const args = ["config", "write", file, proto === null ? "--global" : `--proto=${proto}`, `--expect=${body.expect}`];
        const text = body.text;
        return perform(
          c,
          { action, proto, service: null },
          async () => {
            await runNebula(cli, args, text);
            store.noteConfigChange(proto, now());
            return {};
          },
          changedFailure,
        );
      });
    }
  }

  // The MCP servers of Claude (ADR 0022), global or of a Proto, as the CLI reads them: never a token, only
  // whether each one is there. Reading is no action.
  api.get("/configurations/global/mcp", async (c) => c.json({ mcp: await readJson<McpConfig>(["config", "mcp", "show", "--global"]) }));

  api.get("/configurations/protos/:name/mcp", async (c) =>
    c.json({ mcp: await readJson<McpConfig>(["config", "mcp", "show", `--proto=${c.req.param("name")}`]) }),
  );

  // Adds (its name in the body, never over a server of that name), edits or removes a server, only if the servers are still those read
  // (expect): the CLI refuses it otherwise (changed in the answer). Its tokens go to the CLI on its input,
  // never as arguments, and never come back: neither in the answer nor in Activity. Each session it
  // concerns reads it once restarted: noted, never restarted from here.
  for (const level of ["/configurations/global/mcp", "/configurations/protos/:name/mcp"]) {
    api.post(level, async (c) => {
      const body = (await c.req.json().catch(() => null)) as Record<string, unknown> | null;
      if (typeof body?.name !== "string" || !MCP_NAME.test(body.name)) {
        return c.json({ error: "Give the name of the MCP server: letters, digits, - and _." }, 400);
      }
      return changeMcp(c, body.name, "config-mcp-add", body);
    });
    api.post(`${level}/:server`, async (c) => {
      const body = (await c.req.json().catch(() => null)) as Record<string, unknown> | null;
      return changeMcp(c, c.req.param("server"), "config-mcp-edit", body);
    });
    api.post(`${level}/:server/remove`, async (c) => {
      const body = (await c.req.json().catch(() => null)) as Record<string, unknown> | null;
      return changeMcp(c, c.req.param("server"), "config-mcp-remove", body);
    });
  }

  /** Runs nebula config mcp set or remove on a server of the level of the route, once the body is checked. */
  function changeMcp(c: Context<Env>, name: string, action: "config-mcp-add" | "config-mcp-edit" | "config-mcp-remove", body: Record<string, unknown> | null) {
    const removing = action === "config-mcp-remove";
    const tokens = body?.tokens ?? {};
    if (
      typeof body?.expect !== "string" ||
      !EXPECTED_DIGEST.test(body.expect) ||
      (!removing && (!isRecord(body.server) || !isRecord(tokens) || !Object.values(tokens).every((value) => value === null || typeof value === "string")))
    ) {
      return c.json({ error: "Give the server, its tokens by name, and the SHA-256 of the servers it changes." }, 400);
    }
    const proto = c.req.param("name") ?? null;
    const args = ["config", "mcp", removing ? "remove" : "set", proto === null ? "--global" : `--proto=${proto}`, `--expect=${body.expect}`, ...(action === "config-mcp-add" ? ["--new"] : []), "--", name];
    const input = removing ? undefined : JSON.stringify({ server: body.server, tokens });
    return perform(
      c,
      { action, proto, service: null, mcp: name },
      async () => {
        await runNebula(cli, args, input);
        store.noteConfigChange(proto, now());
        return {};
      },
      changedFailure,
    );
  }

  // The marketplaces and plugins of Claude, global or of a Proto, as the CLI reads them through claude
  // plugin, with the Skills of each plugin also copied as Skills. Reading is no action.
  api.get("/configurations/global/plugins", async (c) => c.json({ plugins: await readJson<PluginConfig>(["config", "plugin", "show", "--global"]) }));

  api.get("/configurations/protos/:name/plugins", async (c) =>
    c.json({ plugins: await readJson<PluginConfig>(["config", "plugin", "show", `--proto=${c.req.param("name")}`]) }),
  );

  // Adds a marketplace (a repository of GitHub, maybe pinned on a ref), removes one, or installs, enables,
  // disables, updates or uninstalls a plugin: the CLI runs claude plugin, at the scope of the level. Each
  // session it concerns loads it once restarted: noted, never restarted from here.
  for (const level of ["/configurations/global/plugins", "/configurations/protos/:name/plugins"]) {
    api.post(`${level}/marketplaces`, async (c) => {
      const body = (await c.req.json().catch(() => null)) as { address?: unknown; ref?: unknown } | null;
      const address = typeof body?.address === "string" ? body.address.trim() : "";
      const ref = typeof body?.ref === "string" && body.ref.trim() !== "" ? body.ref.trim() : null;
      if (address === "" || (body?.ref !== undefined && body.ref !== null && typeof body.ref !== "string")) {
        return c.json({ error: "Give the repository of GitHub of the marketplace, and the ref to pin it on if any." }, 400);
      }
      const proto = c.req.param("name") ?? null;
      return changePlugins(c, { action: "config-marketplace-add", proto, service: null, marketplace: marketplaceLabel(address, ref) }, [
        "marketplace",
        "add",
        ...(ref === null ? [] : [`--ref=${ref}`]),
        "--",
        address,
      ]);
    });

    api.post(`${level}/marketplaces/:marketplace/remove`, (c) => {
      const proto = c.req.param("name") ?? null;
      const marketplace = c.req.param("marketplace");
      return changePlugins(c, { action: "config-marketplace-remove", proto, service: null, marketplace }, ["marketplace", "remove", "--", marketplace]);
    });

    api.post(`${level}/:plugin/:verb`, (c) => {
      const verb = c.req.param("verb");
      if (!(PLUGIN_VERBS as readonly string[]).includes(verb)) return c.json({ error: `Unknown action on a plugin: ${verb}.` }, 404);
      const proto = c.req.param("name") ?? null;
      const plugin = c.req.param("plugin");
      return changePlugins(c, { action: `config-plugin-${verb as PluginVerb}`, proto, service: null, plugin }, [verb, "--", plugin]);
    });
  }

  /** Runs nebula config plugin at the level of the target, its arguments after the level. */
  function changePlugins(c: Context<Env>, what: ActionTarget, args: string[]) {
    const level = what.proto === null ? "--global" : `--proto=${what.proto}`;
    // The level goes before "--": after it, every word is a name.
    const split = args.indexOf("--");
    const full = ["config", "plugin", ...args.slice(0, split), level, ...args.slice(split)];
    return perform(
      c,
      what,
      async () => {
        await runNebula(cli, full);
        store.noteConfigChange(what.proto, now());
        return {};
      },
      (error) => (error instanceof NebulaError ? { status: 502, body: {} } : null),
    );
  }

  // The GitHub connections (ADR 0035), as the CLI last read them on GitHub; read again there, whatever a return of GitHub
  // after an installation or a change says: it carries no state, and nothing of it is trusted.
  // Neither a webhook nor a timer: listing them, as the Inbox of a Device does, has GitHub read again behind its back when
  // the last reading is old; the answer is the last known state, which the CLI marks as such while GitHub is unreachable.
  let refreshedAt = -Infinity;
  let refreshing: Promise<unknown> | null = null;
  function refreshConnections(): Promise<GithubConnections> {
    refreshedAt = now();
    // One at a time, each after the one before: an older reading never overwrites a newer one.
    const previous = refreshing ?? Promise.resolve();
    const refresh = previous.then(() => readJson<GithubConnections>(["github", "connection", "refresh", "--json"]));
    const settled: Promise<unknown> = refresh
      .catch(() => {})
      .finally(() => {
        if (refreshing === settled) refreshing = null;
      });
    refreshing = settled;
    return refresh;
  }

  api.get("/github/connections", async (c) => {
    const connections = await readJson<GithubConnections>(["github", "connection", "list", "--json"]);
    // Its failure is not that of the list, which a later one tries again.
    if (refreshing === null && now() - refreshedAt >= GITHUB_REFRESH_MS) refreshConnections().catch(() => {});
    return c.json(connections);
  });

  api.post("/github/connections/refresh", async (c) => c.json(await refreshConnections()));

  // Starts to connect an account, once the password is typed again: the CLI makes the manifest of its App, and the session
  // then opens the page whose form posts it to GitHub. The state of that form never reaches the interface.
  api.post("/github/connections", async (c) => {
    const refused = await refusedPassword(c, 403);
    if (refused) return refused;
    const { account, kind, level, createRepositories, organization = false } = (await c.req.json()) as Record<string, unknown>;
    if (
      typeof account !== "string" || account.trim() === "" || typeof createRepositories !== "boolean" ||
      !(CONNECTION_KINDS as readonly unknown[]).includes(kind) || !(CONNECTION_LEVELS as readonly unknown[]).includes(level) ||
      typeof organization !== "boolean"
    ) {
      return c.json({ error: "Give the account of GitHub, its kind, its level, and whether to create repositories." }, 400);
    }
    const name = account.trim();
    // The organization of the Protos (ADR 0038): the CLI gives its App what the Protos need, whatever is asked here.
    const options = [
      `--kind=${kind as string}`,
      `--level=${level as string}`,
      ...(createRepositories ? ["--create-repositories"] : []),
      ...(organization ? ["--organization"] : []),
    ];
    return perform(
      c,
      { action: "connection-start", proto: null, service: null, account: name },
      async () => {
        const start = await readJson<ConnectionStart>(["github", "connection", "start", "--json", OBSERVATORY_ORIGIN_OPTION, ...options, "--", name]);
        return { page: keepStart(c, start) };
      },
      nebulaFailure,
    );
  });

  /** Keeps a start of the CLI for its session, and gives the page it goes on from. */
  function keepStart(c: Context<Env>, start: ConnectionStart): string {
    if (!start.action.startsWith(`${githubUrl}/`)) throw new Error(`The CLI gave a start that is not on GitHub: ${start.action}`);
    const time = now();
    store.keepGithubStart(start, c.get("session").id, time + GITHUB_START_MS, time);
    return `${CONNECT_PAGE}${start.id}`;
  }

  /** The account of a connection, or of a disconnected one, for Activity; null for one the CLI does not know. */
  async function connectionAccount(id: string): Promise<string | null> {
    const { connections, disconnected = [] } = await readJson<GithubConnections>(["github", "connection", "list", "--json"]);
    return [...connections, ...disconnected].find((each) => each.id === id)?.account ?? null;
  }

  // Disconnects an account, once the password is typed again: the CLI uninstalls its App on GitHub, then deletes its key.
  // When GitHub could not be told, nothing is erased and the answer says so (notUninstalled), unless forget asks for it.
  api.post("/github/connections/:id/disconnect", async (c) => {
    const refused = await refusedPassword(c, 403);
    if (refused) return refused;
    const { forget } = (await c.req.json()) as Record<string, unknown>;
    if (typeof forget !== "boolean") return c.json({ error: "Say whether to forget the account when its App cannot be uninstalled." }, 400);
    const id = c.req.param("id");
    const account = await connectionAccount(id);
    if (account === null) return c.json({ error: "No such GitHub connection." }, 404);
    return perform(
      c,
      { action: forget ? "connection-forget" : "connection-disconnect", proto: null, service: null, account },
      async () => ({
        disconnection: await readJson<Disconnection>(["github", "connection", "disconnect", "--json", OBSERVATORY_ORIGIN_OPTION, ...(forget ? ["--forget"] : []), "--", id]),
      }),
      (error) => (error instanceof NebulaError ? { status: 502, body: error.status === NOT_UNINSTALLED_STATUS ? { notUninstalled: true } : {} } : null),
    );
  });

  // Connects again an account whose key is lost, or that was disconnected, once the password is typed again: by a new key
  // of its App, which goes to the CLI on its input and never in Activity, or by a new App, which starts as any connection.
  api.post("/github/connections/:id/reconnect", async (c) => {
    const refused = await refusedPassword(c, 403);
    if (refused) return refused;
    const { key, level, createRepositories } = (await c.req.json()) as Record<string, unknown>;
    const byKey = key !== undefined;
    if (
      byKey
        ? typeof key !== "string" || key.trim() === "" || key.length > MAX_KEY_LENGTH
        : typeof createRepositories !== "boolean" || !(CONNECTION_LEVELS as readonly unknown[]).includes(level)
    ) {
      return c.json({ error: "Give a private key of its App, or the level of a new App and whether it creates repositories." }, 400);
    }
    const id = c.req.param("id");
    const account = await connectionAccount(id);
    if (account === null) return c.json({ error: "No such GitHub connection." }, 404);
    const command = ["github", "connection", "reconnect", "--json", OBSERVATORY_ORIGIN_OPTION];
    return perform(
      c,
      { action: "connection-reconnect", proto: null, service: null, account },
      async () => {
        if (byKey) return { connection: await readJson<GithubConnection>([...command, "--key", "--", id], key as string) };
        const options = [`--level=${level as string}`, ...(createRepositories ? ["--create-repositories"] : [])];
        return { page: keepStart(c, await readJson<ConnectionStart>([...command, ...options, "--", id])) };
      },
      nebulaFailure,
    );
  });

  // GitHub came back with the code of an App it made, through a page of the interface that took the code and the state
  // out of its address: the state must be one this session waits for, used once. The code goes to the CLI on its input.
  // It waits for an action under way; past that, its state stays, and the page, which alone holds the code, tries again.
  api.post("/github/connections/return", async (c) => {
    const body = (await c.req.json().catch(() => null)) as { code?: unknown; state?: unknown } | null;
    const what: ActionTarget = { action: "connection-complete", proto: null, service: null };
    return perform(
      c,
      what,
      async () => {
        const { code, state } = body ?? {};
        const start = typeof state === "string" && RETURN_VALUE.test(state) ? store.takeGithubStart(state, c.get("session").id, now()) : null;
        if (start === null) throw new ReturnRefusal("This return of GitHub is refused: this session waits for no such answer (already used, more than an hour old, or of another session).");
        what.account = start.account;
        if (typeof code !== "string" || !RETURN_VALUE.test(code)) throw new ReturnRefusal("This return of GitHub is refused: it has no code.");
        const connection = await readJson<GithubConnection>(["github", "connection", "complete", "--json", OBSERVATORY_ORIGIN_OPTION, "--", start.id], code);
        return { connection };
      },
      (error) => (error instanceof ReturnRefusal ? { status: 400, body: {} } : nebulaFailure(error)),
      githubReturnWaitMs,
    );
  });

  /**
   * The journal, a page at a time (spec #195): limit entries (ACTIVITY_MAX_PAGE at most; without it, the newest 1000 as
   * the journal always gave them), after the cursor next of the page before, newest or oldest first, filtered by Proto
   * (NURSERY, NO_PROTO), origin, action and result, with the counts of each result and what the filters may offer.
   */
  api.get("/activity", (c) => {
    const query = c.req.query();
    const limit = query.limit === undefined ? 1000 : Number(query.limit);
    if (!Number.isInteger(limit) || limit < 1 || (query.limit !== undefined && limit > ACTIVITY_MAX_PAGE)) {
      return c.json({ error: `Give limit as a whole number from 1 to ${ACTIVITY_MAX_PAGE}.` }, 400);
    }
    const after = query.after === undefined ? null : parseCursor(query.after);
    if (query.after !== undefined && after === null) return c.json({ error: "Give after as the next of the page before." }, 400);
    const order = query.order ?? "newest";
    if (!(ACTIVITY_ORDERS as readonly string[]).includes(order)) return c.json({ error: "Give order as newest or oldest." }, 400);
    const { proto, origin, action, result } = query;
    if (proto !== undefined && (proto === "" || proto.length > 100)) return c.json({ error: "Give proto as the name of a Proto." }, 400);
    if (origin !== undefined && !(ACTIVITY_ORIGINS as readonly string[]).includes(origin)) return c.json({ error: "Unknown origin." }, 400);
    if (action !== undefined && !(ACTIVITY_ACTIONS as readonly string[]).includes(action)) return c.json({ error: "Unknown action." }, 400);
    if (result !== undefined && !(ACTIVITY_RESULTS as readonly string[]).includes(result)) return c.json({ error: "Give result as succeeded, failed or refused." }, 400);
    return c.json(activity.page(now(), { order, after, limit, proto, origin, action, result } as ActivityPageQuery));
  });

  /** The entries per day over the retention of 90 days, in the time zone of the server, refusals counted apart. */
  api.get("/activity/days", (c) => c.json(activity.days(now(), timezone)));

  /** The flag of nebula skill list that checks the newer commits of the sources, when asked. */
  function checkFlag(c: Context<Env>): string[] {
    return c.req.query("check") === "1" ? ["--check"] : [];
  }

  /** Whether force is absent, or a boolean. */
  function isForceValue(value: unknown): boolean {
    return value === undefined || typeof value === "boolean";
  }

  /** Runs nebula skill update at the level of the route, on what (a Skill, or a source). */
  function updateSkills(c: Context<Env>, what: { skills: string[] } | { source: string }, force: boolean, args: string[]) {
    const proto = c.req.param("name") ?? null;
    const level = proto === null ? "--global" : `--proto=${proto}`;
    return perform(
      c,
      { action: skillUpdateAction(force), proto, service: null, ...what },
      async () => {
        await runNebula(cli, ["skill", "update", level, ...(force ? ["--force"] : []), ...args]);
        return {};
      },
      (error) =>
        error instanceof NebulaError ? { status: 502, body: error.status === SKILL_MODIFIED_STATUS ? { modified: true } : {} } : null,
    );
  }

  /** The source and the Skills of the form of an installation, each once; else the answer that refuses it. */
  async function skillsToInstall(c: Context<Env>) {
    const body = (await c.req.json().catch(() => null)) as { address?: unknown; skills?: unknown } | null;
    if (typeof body?.address !== "string" || body.address.trim() === "" || !isNames(body.skills) || body.skills.length === 0) {
      return c.json({ error: "Give the address of the source and the Skills to install." }, 400);
    }
    return { address: body.address.trim(), skills: [...new Set(body.skills)] };
  }

  /** The reason of the request to make a Proto a Privileged Proto, as the CLI lists it; undefined without one or when unread. */
  async function requestReason(proto: string): Promise<string | undefined> {
    try {
      return (await protos()).protos.find((each) => each.name === proto)?.privileged_request?.reason;
    } catch {
      return undefined;
    }
  }

  /** The names of the Protos that exist, as the CLI lists them. */
  async function protoNames(): Promise<string[]> {
    return (await protos()).protos.map((proto) => proto.name);
  }

  /** Writes the state file of the Guests through the CLI; false when it changed since it was read. */
  async function writeGuests(text: string, expected: string): Promise<boolean> {
    try {
      await runNebula(cli, ["guests", "write", `--expect=${expected}`], text);
      return true;
    } catch (error) {
      if (error instanceof NebulaError && error.status === GUESTS_CHANGED_STATUS) return false;
      throw error;
    }
  }

  function guestsView(): GuestsView {
    return { ...readGuests(guests!.file), ownerEmail: guests!.ownerEmail };
  }

  /**
   * Changes the Guests as act runs an action of the CLI: plan checks every value, then gives the change
   * of the state file; once written, the sync starts. A refusal comes back on the field of the form it
   * is about. A sync that cannot start fails nothing: its timer runs it within minutes.
   */
  function actOnGuests(c: Context<Env>, what: ActionTarget, plan: () => Promise<GuestsChange>) {
    return perform(
      c,
      what,
      async () => {
        await updateGuests(guests!.file, await plan(), writeGuests);
        guests!.startSync().catch((error: unknown) => {
          console.error(`Could not start the sync of the Guests: ${error instanceof Error ? error.message : String(error)}; its timer runs it within minutes.`);
        });
        return { guests: guestsView() };
      },
      (error) =>
        error instanceof GuestRefusal
          ? { status: 400, body: { field: error.field } }
          : error instanceof NebulaError
            ? { status: 502, body: {} }
            : null,
    );
  }

  /** What a command of the CLI prints in JSON, with input on its standard input if given. */
  async function readJson<T>(args: string[], input?: string): Promise<T> {
    const output = await runNebula(cli, args, input);
    try {
      return JSON.parse(output) as T;
    } catch {
      throw cliFailure(cli, args, "", `it printed no JSON: ${output.slice(0, 200)}`);
    }
  }

  /**
   * Runs an action through the nebula CLI (perform). A failure gives the message of the CLI as is,
   * and for a form, the field it is about (fieldOf).
   */
  function act(c: Context<Env>, what: ActionTarget, args: string[], fieldOf?: (message: string) => PulsarField | null) {
    return perform(
      c,
      what,
      async () => {
        await runNebula(cli, args);
        return {};
      },
      (error) => (error instanceof NebulaError ? { status: 502, body: fieldOf ? { field: fieldOf(error.message) } : {} } : null),
    );
  }

  /** How the failure of the CLI is answered: its message as is. */
  function nebulaFailure(error: unknown) {
    return error instanceof NebulaError ? { status: 502 as const, body: {} } : null;
  }

  /** How the failure of a write over a file read before (--expect) is answered: changed when the file changed since. */
  function changedFailure(error: unknown) {
    return error instanceof NebulaError ? { status: 502 as const, body: error.status === FILE_CHANGED_STATUS ? { changed: true } : {} } : null;
  }

  /**
   * The procedure of every action of the Observatory: one at a time on the same Proto, Pulsar, the
   * disk of Docker (DOCKER_DISK), all the Pulsars (ALL_PULSARS) or the Guests (ALL_GUESTS); written
   * in Activity, succeeded or failed. step does it, and gives what the answer adds to its entry;
   * failure tells how a failure it knows is answered, its message as is, and null for any other,
   * which is no failure of the action but an internal error. waitMs: how long it waits for the action under way, if any,
   * and then its refusal is written in Activity too.
   */
  async function perform(
    c: Context<Env>,
    what: ActionTarget,
    step: () => Promise<Record<string, unknown>>,
    failure: (error: unknown) => { status: 400 | 502; body: Record<string, unknown> } | null,
    waitMs = 0,
  ) {
    const key = actionKey(what);
    if (waitMs > 0) {
      const deadline = Date.now() + waitMs;
      while (busy.has(key) && Date.now() < deadline) await new Promise((resolve) => setTimeout(resolve, BUSY_POLL_MS));
      if (busy.has(key)) activity.record({ at: now(), ...what, result: "failed", error: busyMessage(key, what) });
    }
    return exclusively(c, what, async () => {
      const at = now();
      try {
        const answer = await step();
        return c.json({ entry: activity.record({ at, ...what, result: "succeeded", error: null }), ...answer });
      } catch (error) {
        const known = failure(error);
        if (known === null) throw error;
        const message = (error as Error).message;
        const entry = activity.record({ at, ...what, result: "failed", error: message });
        return c.json({ error: message, ...known.body, entry }, known.status);
      }
    });
  }

  function busyMessage(key: string, what: ActionTarget): string {
    let on = BUSY_NAMES[key] ?? key;
    if (what.pulsar !== undefined) on = `the Pulsar ${what.pulsar} of ${what.proto}`;
    else if (what.chart !== undefined) on = `the Chart ${what.chart} of ${what.proto}`;
    return `An action is already running on ${on}: wait for it to end.`;
  }

  /**
   * Runs run alone on what it acts on: one action at a time on the same Proto, Pulsar, the disk of Docker (DOCKER_DISK),
   * all the Pulsars (ALL_PULSARS) or the Guests (ALL_GUESTS); 409 while another runs.
   */
  async function exclusively(c: Context<Env>, what: ActionTarget, run: () => Promise<Response>) {
    const key = actionKey(what);
    if (busy.has(key)) {
      return c.json({ error: busyMessage(key, what) }, 409);
    }
    busy.add(key);
    try {
      return await run();
    } finally {
      busy.delete(key);
    }
  }

  // The history of the metrics of the server and of each Proto, the average and the maximum of each
  // period: by automatic buckets of the range, or by steps (?step=1h for the sky, 30m for its matrix).
  api.get("/metrics/history", (c) => {
    const query = readHistoryQuery(c.req.query("range"), c.req.query("step"), "24h");
    if ("error" in query) return c.json({ error: query.error }, 400);
    return c.json(metrics.history(query.range, query.step));
  });

  // The metrics, live: the last sample at once, then each new one, once a minute.
  api.get("/metrics/events", (c) => liveStream(c, (send) => metrics.subscribe((sample) => send("sample", sample))));

  /**
   * A stream of server-sent events, fed by subscribe until the Device leaves, or until the feed ends
   * it. It ends with its session: a Device logged out, or lost and logged out from another one, stops
   * receiving it.
   */
  function liveStream(
    c: Context<Env>,
    subscribe: (send: (event: string, data: unknown) => void, end: () => void) => () => void,
  ) {
    const session = c.get("session");
    return streamSSE(c, async (stream) => {
      let closed = false;
      let wake = () => {};
      const close = () => {
        closed = true;
        wake();
      };
      stream.onAbort(close);
      // The events in order, each written before the stream closes: the last one often ends it.
      let writing = Promise.resolve();
      const unsubscribe = subscribe((event, data) => {
        // A write fails once the Device left: onAbort ends the stream.
        writing = writing.then(() => stream.writeSSE({ event, data: JSON.stringify(data) })).catch(() => {});
      }, close);
      while (!closed && store.hasSession(session.id, now())) {
        await stream.write(": keep-alive\n\n");
        await new Promise<void>((resolve) => {
          // Closed during the write above: no wait.
          if (closed) return resolve();
          const timer = setTimeout(resolve, heartbeatMs);
          wake = () => {
            clearTimeout(timer);
            resolve();
          };
        });
      }
      unsubscribe();
      await writing;
    });
  }

  api.all("*", (c) => c.json({ error: "Not found." }, 404));

  app.route("/api", api);

  // The page a GitHub connection starts from, for the session that started it.
  app.get(`${CONNECT_PAGE}:id`, (c) => {
    const token = getCookie(c, SESSION_COOKIE);
    const session = token ? store.touchSession(token, now()) : null;
    const start = session ? store.githubStart(c.req.param("id"), session.id, now()) : null;
    if (start === null) return c.redirect("/account", 303);
    c.header("Cache-Control", "no-store");
    return c.html(connectPage(start, start.state, c.req.query("lang"), c.req.query("theme")));
  });

  if (publicDir) {
    // Built files have the digest of their content in their name: the browser keeps them.
    app.use("/assets/*", cacheControl("public, max-age=31536000, immutable"), serveStatic({ root: publicDir }));
    const page = [cacheControl("no-cache"), serveStatic({ root: publicDir, path: "index.html" })] as const;
    app.get("/", ...page);
    app.use(serveStatic({ root: publicDir, index: "" }));
    // Every other route is one of the interface (Vue Router): the same page.
    app.get("*", ...page);
  }
  return app;
}

/** The SHA-256 of a text as the CLI writes it, in UTF-8: what --expect takes next. */
function digestOf(text: string): string {
  return createHash("sha256").update(text, "utf8").digest("hex");
}

/** A list of names, each a string that is not empty. */
function isNames(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((name) => typeof name === "string" && name !== "");
}

/** Clears the cookie of a session that was just ended, and keeps the sliding refresh from setting it again. */
function endSession(c: Context<Env>) {
  c.set("ended", true);
  deleteCookie(c, SESSION_COOKIE, { path: "/", secure: true });
  return c.body(null, 204);
}

function connectionAddress(c: Context): string {
  return getConnInfo(c).remote.address ?? "unknown";
}

function cacheControl(value: string): MiddlewareHandler {
  return async (c, next) => {
    await next();
    if (c.res.ok) c.header("Cache-Control", value);
  };
}

function setSessionCookie(c: Parameters<typeof setCookie>[0], token: string) {
  setCookie(c, SESSION_COOKIE, token, {
    path: "/",
    secure: true,
    httpOnly: true,
    sameSite: "Strict",
    maxAge: SESSION_LIFETIME_MS / 1000,
  });
}
