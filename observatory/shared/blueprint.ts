// Shared by the server and the interface: the Blueprint of a Proto (ADR 0033), its nebula.blueprint.yml, as nebula proto
// blueprint show --json gives it (its format is in nebula proto blueprint --help), and the check of a Blueprint, as nebula
// proto install --plan gives it too. Never a value of a secret: a default is one the author marked as none.

/** How a variable of the .env gets its value at the installation: given then, random, or the default of the Blueprint. */
export type BlueprintEnvMode = "provide" | "generate" | "default";

export interface BlueprintVariable {
  name: string;
  description: string | null;
  mode: BlueprintEnvMode;
  /** The default, for the mode default alone: never a secret. */
  default: string | null;
}

export interface BlueprintToken {
  /** NEBULA_MCP_..., as the .mcp.json of the Proto calls it. */
  name: string;
  description: string | null;
}

export interface BlueprintPreview {
  service: string;
  port: number | null;
  /** The subdomain it suggests; null to leave it to Nebula. */
  subdomain: string | null;
}

export interface BlueprintPulsar {
  name: string;
  kind: "shell" | "claude";
  /** As OnCalendar= of systemd, in the time zone of the Nebula that installs it. */
  schedule: string;
  /** shell alone. */
  command?: string;
  /** claude alone. */
  prompt?: string;
}

/** What a valid Blueprint declares, each key present. */
export interface Blueprint {
  version: number;
  env: BlueprintVariable[];
  mcp_tokens: BlueprintToken[];
  previews: BlueprintPreview[];
  pulsars: BlueprintPulsar[];
  /** A ceiling of memory, as nebula proto limit --memory takes it (4G); null without one. */
  memory_max: string | null;
  /** The reason of a request for a Privileged Proto, never a grant; null without one. */
  privileged: { reason: string } | null;
}

/** An error of a Blueprint, with its line (null for the whole file) and where it is (previews[0].port; null for the whole file). */
export interface BlueprintError {
  line: number | null;
  key: string | null;
  message: string;
}

/** What nebula reads of the text of a Blueprint. */
export interface BlueprintCheck {
  /** False with an error: blueprint is then null. */
  valid: boolean;
  /** The version it declares; null without one. */
  version: number | null;
  /** Whether it is of a version newer than nebula reads: what nebula knows is read, the rest ignored. */
  newer: boolean;
  errors: BlueprintError[];
  /** Each key nebula does not know, ignored. */
  ignored: { line: number; key: string }[];
  blueprint: Blueprint | null;
}

/** The Blueprint of a Proto, as nebula proto blueprint show --json gives it. */
export interface ProtoBlueprint {
  proto: string;
  /** nebula.blueprint.yml at the root of its folder. */
  path: string;
  /** Its SHA-256, for expect; none without it. */
  sha256: string;
  /** What nebula reads of it; null without it. */
  check: BlueprintCheck | null;
}

/** The exit status of nebula proto blueprint export when the Blueprint changed since it was read, by the session maybe. */
export const BLUEPRINT_CHANGED_STATUS = 3;

/** The route of the Blueprint of a Proto in the API. */
export function blueprintPath(proto: string): string {
  return `/protos/${encodeURIComponent(proto)}/blueprint`;
}
