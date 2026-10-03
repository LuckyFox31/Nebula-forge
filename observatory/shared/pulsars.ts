// Shared by the server and the interface: the Pulsars and their Pulses, as nebula pulsar list --json
// and nebula pulse list|show --json give them (their formats are in their --help), and as the API
// serves them.

export type PulsarKind = "shell" | "claude";

/** A Pulsar as nebula pulsar list --json gives it. */
export interface CliPulsar {
  proto: string;
  name: string;
  kind: PulsarKind;
  /** shell only: the command, run by bash in a clone of the Proto. */
  command?: string;
  /** claude only: the prompt, run by claude -p in a clone of the Proto. */
  prompt?: string;
  /** When it runs, as OnCalendar= of systemd, in the time zone of the server. */
  schedule: string;
  /** Whether its changes may leave the clone, as a draft pull request from pulsar/<name>. */
  modify: boolean;
  /** The maximum duration of a Pulse, in minutes. */
  timeout: number;
  /** claude only. */
  max_turns?: number;
  /** claude only: default, opus, sonnet or haiku. */
  model?: string;
  /** false while paused: its timer is stopped. */
  enabled: boolean;
  /** When its schedule next comes, in UTC; null while it or all the Pulsars are paused, or when it never comes again. */
  next: string | null;
}

/** success, failure, timeout, quota or skipped: see nebula pulse list --help. */
export type PulseStatus = "success" | "failure" | "timeout" | "quota" | "skipped";

/** A Pulse as nebula pulse list --json gives it: its report, without its output. */
export interface PulseSummary {
  id: string;
  proto: string;
  pulsar: string;
  kind: PulsarKind;
  status: PulseStatus;
  /** Why it was skipped; else null. */
  reason: string | null;
  /** ISO 8601, with the offset of the server. */
  started: string;
  /** In seconds. */
  duration: number;
  /** Of the command, or of claude; null when it did not end by itself. */
  exit_code: number | null;
  /** claude only: the turns Claude took; else null. */
  turns: number | null;
  /** The draft pull request it opened or updated; else null. */
  pull_request: string | null;
  /** The clone a Pulse that did not pass keeps until the next Pulse of its Pulsar; else null. */
  clone: string | null;
}

/** The report of a Pulse as nebula pulse show --json gives it. */
export interface PulseReport extends PulseSummary {
  /** The end of what the command printed, or the final message of Claude, 64 KiB at most. */
  output: string;
}

/** What nebula pulsar list --json prints. */
export interface PulsarList {
  pulsars: CliPulsar[];
  /** true while all the Pulsars are paused: each Pulse is skipped. */
  paused: boolean;
}

/** What nebula pulse list --json prints, and the API serves as the history of a Pulsar: newest first. */
export interface PulseList {
  pulses: PulseSummary[];
}

/** A Pulsar as the API serves it: with its last Pulse, if any. */
export interface Pulsar extends CliPulsar {
  lastPulse: PulseSummary | null;
}

/** What the API serves of the Pulsars of a Proto. */
export interface PulsarsState {
  pulsars: Pulsar[];
  /** true while all the Pulsars are paused: each Pulse is skipped. */
  paused: boolean;
}

/** The models of a claude Pulsar, as the CLI takes them: default is the one of the subscription. */
export const PULSAR_MODELS = ["default", "opus", "sonnet", "haiku"] as const;

/** The defaults of the CLI, which a new Pulsar starts from: see nebula pulsar create --help. */
export const DEFAULT_TIMEOUT = 30;
export const DEFAULT_MAX_TURNS = 50;

/** A field of the form of a Pulsar: text is its command (shell) or its prompt (claude). */
export type PulsarField = "name" | "kind" | "text" | "schedule" | "modify" | "timeout" | "max_turns" | "model";

/**
 * The form of a Pulsar, as the API takes it: all of it to create one (only the name, the kind, the
 * text and the schedule are needed, the CLI gives the rest its defaults), what changes to edit one.
 */
export interface PulsarForm {
  /** Only to create one: a Pulsar keeps its name. */
  name?: string;
  kind?: PulsarKind;
  /** The command of a shell Pulsar, or the prompt of a claude one: given with its kind. */
  text?: string;
  schedule?: string;
  modify?: boolean;
  /** In minutes. */
  timeout?: number;
  /** claude only, like model: never given to a shell Pulsar. */
  max_turns?: number;
  model?: string;
}

/** What the API answers to a form it or the CLI refused: the message, and the field it is about, if any. */
export interface PulsarRefusal {
  error: string;
  field: PulsarField | null;
}
