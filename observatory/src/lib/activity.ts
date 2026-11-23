import { type ActionTarget, type ActivityAction, isChartAction, isCodeServerAction, isConfigAction, isConnectionAction, isEnvAction, isInstallAction, isMcpAction, isPluginAction, isPrivilegedAction, isPulsarsSwitch, type PrivilegedAction, isSkillUpdate, NURSERY, sessionAction } from "../../shared/activity";
import { i18n } from "@/i18n";

// What an action says, in the language of the interface: "Restart web of shop" as Activity lists it,
// "Restart web of shop…" while it runs, "Restart web of shop: done" once it succeeded. Each language
// orders the verb and the subject itself (activity.label).

type Verb =
  | "start"
  | "stop"
  | "restart"
  | "expose"
  | "unexpose"
  | "create"
  | "delete"
  | "clean"
  | "purge"
  | "edit"
  | "pause"
  | "resume"
  | "run"
  | "expire"
  | "sync"
  | "invite"
  | "extend"
  | "remove"
  | "enable"
  | "disable"
  | "install"
  | "update"
  | "overwrite"
  | "add"
  | "uninstall"
  | "request"
  | "approve"
  | "deny"
  | "grant"
  | "revoke"
  | "set"
  | "generate"
  | "export"
  | "declare"
  | "save"
  | "rename"
  | "connect" | "disconnect" | "forget" | "reconnect"
  | "docker"
  | "nebula";

const VERBS: Record<ActivityAction, Verb> = {
  start: "start",
  stop: "stop",
  restart: "restart",
  expose: "expose",
  unexpose: "unexpose",
  "session-start": "start",
  "session-stop": "stop",
  "session-restart": "restart",
  "code-server-start": "start",
  "code-server-stop": "stop",
  create: "create",
  delete: "delete",
  "delete-with-volumes": "delete",
  "docker-clean": "clean",
  "volume-delete": "delete",
  "volume-prune": "purge",
  "pulsar-create": "create",
  "pulsar-edit": "edit",
  "pulsar-pause": "pause",
  "pulsar-resume": "resume",
  "pulsar-delete": "delete",
  "pulsar-run": "run",
  "pulsars-pause-all": "pause",
  "pulsars-resume-all": "resume",
  "guest-invite": "invite",
  "guest-extend": "extend",
  "guest-protos": "edit",
  "guest-remove": "remove",
  "sharing-mfa-on": "enable",
  "sharing-mfa-off": "disable",
  "guest-expire": "expire",
  "guests-sync": "sync",
  "skill-add": "install",
  "skill-update": "update",
  "skill-overwrite": "overwrite",
  "skill-remove": "remove",
  "config-settings": "edit",
  "config-claude-md": "edit",
  "config-mcp-add": "add",
  "config-mcp-edit": "edit",
  "config-mcp-remove": "remove",
  "config-marketplace-add": "add",
  "config-marketplace-remove": "remove",
  "config-plugin-install": "install",
  "config-plugin-enable": "enable",
  "config-plugin-disable": "disable",
  "config-plugin-update": "update",
  "config-plugin-uninstall": "uninstall",
  "privileged-request": "request",
  "privileged-approve": "approve",
  "privileged-deny": "deny",
  "privileged-grant": "grant",
  "privileged-revoke": "revoke",
  "memory-limit": "set",
  "env-set": "set",
  "env-generate": "generate",
  "env-remove": "remove",
  "blueprint-export": "export",
  "blueprint-declare": "declare",
  "chart-create": "create",
  "chart-write": "save",
  "chart-rename": "rename",
  "chart-remove": "remove",
  "connection-start": "start",
  "connection-complete": "connect",
  "connection-disconnect": "disconnect",
  "connection-forget": "forget",
  "connection-reconnect": "reconnect",
  docker: "docker",
  nebula: "nebula",
  "install-clone": "install",
  "install-folder": "install",
  "install-trust": "install",
  "install-env": "install",
  "install-mcp-tokens": "install",
  "install-mcp-servers": "install",
  "install-session": "install",
  "install-memory-limit": "install",
  "install-compose": "install",
  "install-previews": "install",
  "install-pulsars": "install",
  "install-privileged": "install",
};

/** What an action on a Privileged Proto is on: the request, the decision on it, the grant or the Privileged Proto itself. */
const PRIVILEGED_SUBJECTS: Record<PrivilegedAction, string> = {
  "privileged-request": "privilegeRequest",
  "privileged-approve": "privilegeDecision",
  "privileged-deny": "privilegeDecision",
  "privileged-grant": "privilegeGrant",
  "privileged-revoke": "privileged",
};

const t = (key: string, values: Record<string, unknown> = {}, plural?: number) =>
  plural === undefined ? i18n.global.t(key, values) : i18n.global.t(key, values, plural);

/**
 * What the action is on: "web of shop", "shop", "shop and its volumes", "the Claude session of shop",
 * "the Nursery", "Docker", "the volume shop_db", "the orphan volumes old_db, scratch", "the Pulsar
 * nightly of shop", "all the Pulsars", "the Guest alice@example.com on shop, blog", "the Protos of the
 * Guest alice@example.com: shop", "the access of the Guest alice@example.com", "the MFA of the Guests
 * of shop", "the Guests with Cloudflare Access", "the global Skills tdd, grilling from mattpocock/skills",
 * "the global Skill tdd", "the Skill tdd of shop from mattpocock/skills", "the Skill tdd of shop",
 * "the global Skills from mattpocock/skills", "the Skills of shop from mattpocock/skills", "the global
 * settings of Claude", "the CLAUDE.md of shop", "the global MCP server linear", "the MCP server linear of
 * shop", "the global marketplace mattpocock/skills", "the marketplace mattpocock of shop", "the global plugin
 * tdd@mattpocock", "the plugin tdd@mattpocock of shop", "the variable API_KEY of shop", "the Blueprint of shop", "the variable API_KEY in the Blueprint of shop", "the variables of the .env in the Blueprint of shop", "the Chart architecture of shop", "the Chart flow of shop to architecture", "a Privileged Proto for shop", "the request of shop for a Privileged Proto", "a Privileged
 * Proto to shop", "the Privileged Proto shop".
 */
export function actionSubject({ action, proto, service, volumes = [], pulsar, guest, protos = [], skills = [], source, mcp, plugin, marketplace, variable, chart, renamed, account }: ActionTarget): string {
  if (isConnectionAction(action)) {
    if (account === undefined) return t("activity.subjects.githubReturn");
    return t(action === "connection-start" ? "activity.subjects.githubStart" : "activity.subjects.githubAccount", { account });
  }
  if (action === "chart-rename") return t("activity.subjects.chartRenamed", { chart, proto, renamed });
  if (isChartAction(action)) return t("activity.subjects.chart", { chart, proto });
  if (isEnvAction(action)) return t("activity.subjects.variable", { variable, proto });
  if (action === "skill-add") {
    const values = { skills: skills.join(", "), source, proto };
    return t(proto === null ? "activity.subjects.globalSkillsFrom" : "activity.subjects.protoSkillsFrom", values, skills.length);
  }
  if (isSkillUpdate(action) && source !== undefined) {
    return t(proto === null ? "activity.subjects.globalSkillsOfSource" : "activity.subjects.protoSkillsOfSource", { source, proto });
  }
  if (action === "skill-remove" || isSkillUpdate(action)) return t(proto === null ? "activity.subjects.globalSkill" : "activity.subjects.protoSkill", { skills: skills.join(", "), proto });
  if (isPluginAction(action)) {
    const what = plugin === undefined ? "Marketplace" : "Plugin";
    return t(proto === null ? `activity.subjects.global${what}` : `activity.subjects.proto${what}`, { plugin, marketplace, proto });
  }
  if (isMcpAction(action)) return t(proto === null ? "activity.subjects.globalMcp" : "activity.subjects.protoMcp", { mcp, proto });
  if (isConfigAction(action)) {
    const file = action === "config-settings" ? "Settings" : "ClaudeMd";
    return t(proto === null ? `activity.subjects.global${file}` : `activity.subjects.proto${file}`, { proto });
  }
  if (isPrivilegedAction(action)) return t(`activity.subjects.${PRIVILEGED_SUBJECTS[action]}`, { proto });
  if (action === "memory-limit") return t("activity.subjects.memoryLimit", { proto });
  if (isInstallAction(action)) return t("activity.subjects.installStep", { proto, step: t(`repositories.stepNames.${action.slice("install-".length)}`) });
  if (action === "blueprint-export") return t("activity.subjects.blueprint", { proto });
  if (action === "blueprint-declare") return variable === undefined ? t("activity.subjects.blueprintEnv", { proto }) : t("activity.subjects.blueprintVariable", { variable, proto });
  if (action === "guest-invite") return t("activity.subjects.guestOn", { guest, protos: protos.join(", ") });
  if (action === "guest-protos") {
    return protos.length ? t("activity.subjects.guestProtos", { guest, protos: protos.join(", ") }) : t("activity.subjects.guestNoProtos", { guest });
  }
  if (action === "guest-remove") return t("activity.subjects.guest", { guest });
  if (action === "guest-extend" || action === "guest-expire") return t("activity.subjects.guestAccess", { guest });
  if (action === "sharing-mfa-on" || action === "sharing-mfa-off") return t("activity.subjects.guestsMfa", { proto });
  if (action === "guests-sync") return t("activity.subjects.guests");
  if (pulsar !== undefined) return t("activity.subjects.pulsar", { pulsar, proto });
  if (isPulsarsSwitch(action)) return t("activity.subjects.allPulsars");
  if (action === "docker-clean") return t("activity.subjects.docker");
  if (action === "volume-delete") return t("activity.subjects.volume", { volumes: volumes.join(", ") });
  if (action === "volume-prune") return t("activity.subjects.orphans", { volumes: volumes.join(", ") }, volumes.length);
  if (sessionAction(action)) return proto === NURSERY ? t("activity.subjects.nursery") : t("activity.subjects.session", { proto });
  if (isCodeServerAction(action)) return t("activity.subjects.codeServer", { proto });
  if (action === "delete-with-volumes") return t("activity.subjects.withVolumes", { proto });
  // A command the Nursery asked for, on no Proto, that the warden refused (ADR 0029).
  if (action === "nebula" && proto === null) return t("activity.subjects.nursery");
  return service ? t("activity.subjects.service", { service, proto }) : (proto ?? "");
}

/** The verb of an action, alone: "Restart". */
export function actionVerb(action: ActivityAction): string {
  return t(`activity.verbs.${VERBS[action]}`);
}

/** The action, as Activity lists it: "Restart web of shop". */
export function actionLabel(target: ActionTarget): string {
  return t("activity.label", { verb: actionVerb(target.action), subject: actionSubject(target) });
}

/** While it runs: "Restart web of shop…". */
export function actionPending(target: ActionTarget): string {
  return `${actionLabel(target)}…`;
}

/** Once it succeeded: "Restart web of shop: done". */
export function actionDone(target: ActionTarget): string {
  return t("activity.done", { action: actionLabel(target) });
}
