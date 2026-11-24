import { defineStore } from "pinia";
import { ref } from "vue";
import { toast } from "vue-sonner";
import {
  type ActionTarget,
  type ActivityAction,
  actionKey,
  type ChartAction,
  DISK_ACTIONS,
  isCodeServerAction,
  isConfigAction,
  isEnvAction,
  isMcpAction,
  isPluginAction,
  isDeletion,
  isPrivilegedAction,
  isPulsarsSwitch,
  isSkillAction,
  isSkillUpdate,
  LIFECYCLE_ACTIONS,
  type PulsarAction,
  type PulsarsSwitchAction,
  sessionAction,
} from "../../shared/activity";
import { configFile, configPath } from "../../shared/claude-config";
import { mcpPath } from "../../shared/mcp";
import { envPath } from "../../shared/env";
import { blueprintPath } from "../../shared/blueprint";
import { pluginsPath } from "../../shared/plugins";
import { chartPath } from "../../shared/charts";
import { ApiError, api, errorMessage } from "@/lib/api";
import { actionDone, actionLabel, actionPending } from "@/lib/activity";

/** The actions on the disk of Docker, on no Proto. */
export type DiskAction = (typeof DISK_ACTIONS)[number];

/** Where an action on a Proto stands: running, then succeeded or failed with the message of the CLI. */
export interface ActionState {
  target: ActionTarget;
  status: "running" | "succeeded" | "failed";
  message: string;
  /** The field of the form a failure is about, when the API tells it (the form of a Pulsar); null otherwise. */
  field: string | null;
  /** Whether the failure is the refusal of a Skill modified in place since installed. */
  modified: boolean;
  /** Whether the failure is the refusal of a file of the configuration changed since it was read. */
  changed: boolean;
  /** What a success leaves to do, in the words of the CLI (the access to the repository of a new Proto); null without any. */
  warning: string | null;
}

// The actions on the Protos, one at a time per Proto: kept here, and not in a page, so that the
// outcome stays shown when the page is left and opened again.
export const useActionsStore = defineStore("actions", () => {
  const states = ref<Record<string, ActionState>>({});
  // The last creation or deletion of a Proto: shown on the overview, where a deleted Proto has no card.
  const lifecycle = ref<ActionState | null>(null);

  /** Whether an action runs on the key of actionKey: a Proto, a Pulsar, the disk of Docker (DOCKER_DISK), all the Pulsars, the Guests (ALL_GUESTS). */
  function running(key: string): boolean {
    return states.value[key]?.status === "running";
  }

  /**
   * Runs an action on a Proto, a single service of it or its Claude session (the Nursery's too), with
   * the body of its form if any; a second one waits for the first. Tells whether it succeeded.
   */
  function run(proto: string, action: ActivityAction, service: string | null = null, body?: unknown): Promise<boolean> {
    return start({ action, proto, service }, body);
  }

  /**
   * Runs an action on the disk of Docker, on the volumes it deletes if any, with the body of its
   * form; one at a time. Tells whether it succeeded.
   */
  function runOnDisk(action: DiskAction, volumes: string[] = [], body?: unknown): Promise<boolean> {
    return start({ action, proto: null, service: null, ...(volumes.length ? { volumes } : {}) }, body);
  }

  /** Runs an action on a Pulsar of a Proto, with the form of the Pulsar for its creation and its edit. */
  function runOnPulsar(proto: string, pulsar: string, action: PulsarAction, body?: unknown): Promise<boolean> {
    return start({ action, proto, service: null, pulsar }, body);
  }

  /** Pauses or resumes all the Pulsars. */
  function runOnAllPulsars(action: PulsarsSwitchAction): Promise<boolean> {
    return start({ action, proto: null, service: null });
  }

  /**
   * Runs an action on the Guests, on one of them (guest) or the setting of a Proto (proto), with the
   * body of its form; one at a time, on all the Guests. Tells whether it succeeded.
   */
  function runOnGuests(target: Omit<ActionTarget, "service">, body?: unknown): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Installs, updates or removes Skills, global (no Proto) or of a Proto, with the body of the form of
   * an installation or an update; one at a time, on all the global Skills, or with the other actions
   * on the Proto.
   * Tells whether it succeeded.
   */
  function runOnSkills(target: Omit<ActionTarget, "service">, body?: unknown): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Writes a file of the configuration of Claude, global (no Proto) or of a Proto, with its text and
   * the SHA-256 of the file read; one at a time, on the global configuration, or with the other actions
   * on the Proto. Tells whether it succeeded.
   */
  function runOnConfig(target: Omit<ActionTarget, "service">, body: { text: string; expect: string }): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Adds, edits or removes an MCP server (target.mcp) of a level, with the servers as read (expect),
   * and for a server its new config and its tokens: these go to the API once, never kept here. One at a
   * time, as the other changes of the configuration. Tells whether it succeeded.
   */
  function runOnMcp(target: Omit<ActionTarget, "service">, body: { expect: string; server?: unknown; tokens?: Record<string, string | null> }): Promise<boolean> {
    return start({ ...target, service: null }, target.action === "config-mcp-add" ? { ...body, name: target.mcp } : body);
  }

  /**
   * Sets, generates or removes a variable (target.variable) of the .env of a Proto, with the .env as read (expect), and
   * the value to set: it goes to the API once, never kept here. One at a time, with the other actions on the Proto.
   * Tells whether it succeeded.
   */
  function runOnEnv(target: Omit<ActionTarget, "service">, body: { expect: string; value?: string }): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Declares a variable (target.variable) in the Blueprint of a Proto with its mode, or the names of its .env it lacks
   * (no variable), over the Blueprint as read (expect); a default marked as no secret goes to the API once, never kept
   * here. One at a time, with the other actions on the Proto. Tells whether it succeeded.
   */
  function runOnBlueprint(target: Omit<ActionTarget, "service">, body: { expect: string } & Record<string, unknown>): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Adds or removes a marketplace (target.marketplace), or acts on a plugin (target.plugin), of a level;
   * the address and ref of a marketplace to add in the body. One at a time, as the other changes of the
   * configuration. Tells whether it succeeded.
   */
  function runOnPlugins(target: Omit<ActionTarget, "service">, body?: { address: string; ref: string | null }): Promise<boolean> {
    return start({ ...target, service: null }, body);
  }

  /**
   * Renames (to target.renamed) or removes a Chart (target.chart) of a Proto, over the Chart as read (expect). One at a
   * time on the same Chart. Tells whether it succeeded.
   */
  function runOnChart(target: Omit<ActionTarget, "service"> & { action: Extract<ChartAction, "chart-rename" | "chart-remove"> }, body: { expect: string }): Promise<boolean> {
    return start({ ...target, service: null }, target.action === "chart-rename" ? { ...body, name: target.renamed } : body);
  }

  async function start(target: ActionTarget, body?: unknown): Promise<boolean> {
    if (running(actionKey(target))) return false;
    set(target, "running", actionPending(target));
    try {
      const answer = await api<{ warning?: string | null } | undefined>(actionPath(target), { method: "POST", body });
      const warning = answer?.warning ?? null;
      set(target, "succeeded", actionDone(target));
      states.value[actionKey(target)]!.warning = warning;
      if (warning) toast.warning(actionDone(target), { description: warning });
      else toast.success(actionDone(target));
      return true;
    } catch (error) {
      const refusal = error instanceof ApiError ? error : null;
      set(target, "failed", errorMessage(error), refusal?.field ?? null, refusal?.modified ?? false, refusal?.changed ?? false);
      toast.error(actionLabel(target), { description: errorMessage(error) });
      return false;
    }
  }

  function set(target: ActionTarget, status: ActionState["status"], message: string, field: string | null = null, modified = false, changed = false) {
    states.value[actionKey(target)] = { target, status, message, field, modified, changed, warning: null };
    if ((LIFECYCLE_ACTIONS as readonly string[]).includes(target.action)) lifecycle.value = states.value[actionKey(target)]!;
  }

  return { states, lifecycle, running, run, runOnDisk, runOnPulsar, runOnAllPulsars, runOnGuests, runOnSkills, runOnConfig, runOnMcp, runOnEnv, runOnBlueprint, runOnPlugins, runOnChart };
});


/** The route of an action in the API. */
function actionPath({ action, proto, service, volumes = [], pulsar, guest, skills = [], mcp, plugin, marketplace, variable, chart }: ActionTarget): string {
  if (action === "chart-rename" || action === "chart-remove") return `${chartPath(proto!, chart!)}/${action.slice("chart-".length)}`;
  if (action === "blueprint-export") return `${blueprintPath(proto!)}/export`;
  if (action === "blueprint-declare") return `${blueprintPath(proto!)}/declare`;
  if (isEnvAction(action)) {
    const path = `${envPath(proto!)}/${encodeURIComponent(variable!)}`;
    return action === "env-set" ? path : `${path}/${action.slice("env-".length)}`;
  }
  if (isPluginAction(action)) {
    if (action === "config-marketplace-add") return `${pluginsPath(proto)}/marketplaces`;
    if (action === "config-marketplace-remove") return `${pluginsPath(proto)}/marketplaces/${encodeURIComponent(marketplace!)}/remove`;
    return `${pluginsPath(proto)}/${encodeURIComponent(plugin!)}/${action.slice("config-plugin-".length)}`;
  }
  if (isMcpAction(action)) {
    if (action === "config-mcp-add") return mcpPath(proto);
    return `${mcpPath(proto)}/${encodeURIComponent(mcp!)}${action === "config-mcp-remove" ? "/remove" : ""}`;
  }
  if (isConfigAction(action)) return `${configPath(proto)}/${configFile(action)}`;
  if (isSkillAction(action)) {
    const level = proto === null ? "/configurations/global/skills" : `/configurations/protos/${encodeURIComponent(proto)}/skills`;
    if (action === "skill-add") return level;
    // An update of every Skill of the level from a source names no Skill.
    if (isSkillUpdate(action)) return skills.length ? `${level}/${encodeURIComponent(skills[0]!)}/update` : `${level}/update`;
    return `${level}/${encodeURIComponent(skills[0]!)}/remove`;
  }
  if (action === "guest-invite") return "/guests";
  if (guest !== undefined) return `/guests/${encodeURIComponent(guest)}/${action.slice("guest-".length)}`;
  if (action === "sharing-mfa-on" || action === "sharing-mfa-off") return `/protos/${encodeURIComponent(proto!)}/sharing`;
  if (isPulsarsSwitch(action)) return `/pulsars/${action.slice("pulsars-".length)}`;
  if (action === "pulsar-create") return `/protos/${encodeURIComponent(proto!)}/pulsars`;
  if (pulsar !== undefined) {
    return `/protos/${encodeURIComponent(proto!)}/pulsars/${encodeURIComponent(pulsar)}/${action.slice("pulsar-".length)}`;
  }
  if (action === "docker-clean") return "/docker/clean";
  if (action === "volume-delete") return `/volumes/${encodeURIComponent(volumes[0]!)}/delete`;
  if (action === "volume-prune") return "/volumes/prune";
  const name = encodeURIComponent(proto!);
  if (isPrivilegedAction(action)) return `/protos/${name}/privileged/${action.slice("privileged-".length)}`;
  const verb = sessionAction(action);
  if (verb) return `/sessions/${name}/${verb}`;
  if (isCodeServerAction(action)) return `/protos/${name}/code-server/${action.slice("code-server-".length)}`;
  if (action === "create") return "/protos";
  if (isDeletion(action)) return `/protos/${name}/delete`;
  return service ? `/protos/${name}/services/${encodeURIComponent(service)}/${action}` : `/protos/${name}/${action}`;
}
