import {
  MAX_RECENT_PULSES,
  PULSE_DAYS,
  RECENT_PULSES,
  type PulsarField,
  type PulsarForm,
  type PulsarList,
  type PulsarsOverview,
  type ProtoPulses,
  type PulsarsState,
  type PulseHistory,
  type PulseSlot,
  type PulseSummary,
} from "../shared/pulsars.ts";
import { firstSlot, HISTORY_RANGES, HISTORY_STEPS, type HistoryRange, type HistoryStep } from "../shared/metrics.ts";

/**
 * The Pulsars of a Proto as the API serves them: each with its last Pulse, the first of its own in
 * the Pulses of the Proto, which the CLI lists newest first.
 */
export function withLastPulses(listed: PulsarList, pulses: PulseSummary[]): PulsarsState {
  const last = new Map<string, PulseSummary>();
  for (const pulse of pulses) if (!last.has(pulse.pulsar)) last.set(pulse.pulsar, pulse);
  return {
    pulsars: listed.pulsars.map((pulsar) => ({ ...pulsar, lastPulse: last.get(pulsar.name) ?? null })),
    paused: listed.paused,
  };
}

/**
 * The Pulsars of every Proto as GET /api/pulsars serves them: each with its last Pulse and its recent
 * ones, newest first, as the CLI lists the Pulses of every Proto. Recent: until RECENT_PULSES of them
 * were not skipped, the skipped ones between them kept, MAX_RECENT_PULSES at most. What they mean (a
 * series of failures, for the Inbox) is read by the interface (src/lib/sky.ts), not here.
 */
export function withRecentPulses(listed: PulsarList, pulses: PulseSummary[]): PulsarsOverview {
  const recent = new Map<string, { pulses: PulseSummary[]; ran: number }>();
  const key = (proto: string, pulsar: string) => `${proto}\u0000${pulsar}`;
  for (const pulse of pulses) {
    const own = recent.get(key(pulse.proto, pulse.pulsar)) ?? { pulses: [], ran: 0 };
    recent.set(key(pulse.proto, pulse.pulsar), own);
    if (own.ran >= RECENT_PULSES || own.pulses.length >= MAX_RECENT_PULSES) continue;
    own.pulses.push(pulse);
    if (pulse.status !== "skipped") own.ran++;
  }
  return {
    pulsars: listed.pulsars.map((pulsar) => {
      const own = recent.get(key(pulsar.proto, pulsar.name))?.pulses ?? [];
      return { ...pulsar, lastPulse: own[0] ?? null, recent: own };
    }),
    paused: listed.paused,
  };
}

/**
 * The Pulses of every Proto counted by period, as GET /api/pulses/history serves them: every period of
 * the range by steps up to the one under way, each Pulse in the period it started in. success counts
 * as succeeded, failure and timeout as failed (as the Inbox reads a failure); skipped and quota in
 * neither. A Pulse whose start cannot be read, or falls outside the range, is left out.
 */
export function pulseHistory(pulses: PulseSummary[], range: HistoryRange, step: HistoryStep, now: number): PulseHistory {
  const bucketMs = HISTORY_STEPS[step];
  const from = firstSlot(range, step, now);
  const slots: PulseSlot[] = Array.from({ length: Math.round(HISTORY_RANGES[range] / bucketMs) }, (_, index) => ({
    at: from + index * bucketMs,
    succeeded: 0,
    failed: 0,
    failing: [],
  }));
  for (const pulse of pulses) {
    const started = Date.parse(pulse.started);
    if (Number.isNaN(started)) continue;
    const slot = slots[Math.floor((started - from) / bucketMs)];
    if (!slot || started < from) continue;
    if (pulse.status === "success") slot.succeeded++;
    else if (pulse.status === "failure" || pulse.status === "timeout") {
      slot.failed++;
      if (!slot.failing.some((one) => one.proto === pulse.proto && one.pulsar === pulse.pulsar)) {
        slot.failing.push({ proto: pulse.proto, pulsar: pulse.pulsar });
      }
    }
  }
  return { range, step, bucketMs, from, slots };
}

/**
 * The Pulses of a Proto over the last PULSE_DAYS days, as GET /api/protos/:name/pulses serves them: those
 * the CLI lists (newest first, its order kept) that started since now less PULSE_DAYS days. The CLI
 * already drops older reports; a Pulse whose start cannot be read is left out too, as it has no day.
 */
export function protoPulses(pulses: PulseSummary[], now: number): ProtoPulses {
  const from = now - PULSE_DAYS * 24 * 60 * 60 * 1000;
  return {
    days: PULSE_DAYS,
    from,
    pulses: pulses.filter((pulse) => {
      const started = Date.parse(pulse.started);
      return !Number.isNaN(started) && started >= from;
    }),
  };
}

/** The options of nebula pulsar create or edit for a form; or why the form cannot be passed to the CLI, and on which field. */
export type PulsarOptions = { options: string[] } | { error: string; field: PulsarField };

/**
 * Turns the form of a Pulsar into the options of nebula pulsar create (creating) or edit. Only the
 * shape of the form is checked here; the CLI judges the values, by its own rules, and its refusals
 * come back on their field (pulsarField). Each value is given with "=": one that starts with a dash
 * stays a value.
 */
export function pulsarOptions(body: unknown, creating: boolean): PulsarOptions {
  const form = (typeof body === "object" && body !== null ? body : {}) as Record<keyof PulsarForm, unknown>;
  const refuse = (field: PulsarField, error: string): PulsarOptions => ({ error, field });
  if (creating && (typeof form.name !== "string" || form.name === "")) return refuse("name", "Give the name of the Pulsar.");
  if (form.kind !== undefined && form.kind !== "shell" && form.kind !== "claude") {
    return refuse("kind", "A Pulsar runs a shell command or a prompt for Claude: choose shell or claude.");
  }
  if ((creating || form.kind !== undefined) && typeof form.text !== "string") {
    return refuse("text", form.kind === "claude" ? "Give the prompt of the Pulsar." : "Give the command of the Pulsar.");
  }
  if (form.text !== undefined && form.kind === undefined) {
    return refuse("kind", "Give the kind of the Pulsar with its command or prompt.");
  }
  if ((creating || form.schedule !== undefined) && typeof form.schedule !== "string") {
    return refuse("schedule", "Give the schedule of the Pulsar.");
  }
  if (form.modify !== undefined && typeof form.modify !== "boolean") {
    return refuse("modify", "Say whether the Pulsar may modify.");
  }
  if (form.timeout !== undefined && !Number.isInteger(form.timeout)) {
    return refuse("timeout", "Give the timeout in whole minutes.");
  }
  if (form.max_turns !== undefined && !Number.isInteger(form.max_turns)) {
    return refuse("max_turns", "Give the maximum number of turns as a whole number.");
  }
  if (form.model !== undefined && typeof form.model !== "string") return refuse("model", "Choose the model of Claude.");

  const options: string[] = [];
  if (form.kind !== undefined) options.push(`--${form.kind}=${form.text}`);
  if (form.schedule !== undefined) options.push(`--schedule=${form.schedule}`);
  if (form.timeout !== undefined) options.push(`--timeout=${form.timeout}`);
  // A Pulsar is created read-only unless told otherwise; an edit says it either way.
  if (form.modify === true) options.push("--modify");
  else if (form.modify === false && !creating) options.push("--no-modify");
  // The CLI refuses them for a shell Pulsar: the form of one may still hold those of its claude past.
  if (form.kind !== "shell") {
    if (form.model !== undefined) options.push(`--model=${form.model}`);
    if (form.max_turns !== undefined) options.push(`--max-turns=${form.max_turns}`);
  }
  return { options };
}

// The refusals of nebula pulsar create and edit, by the start of their message (roles/nebula_cli/files/nebula).
const FIELD_MESSAGES: [RegExp, PulsarField][] = [
  [/^invalid Pulsar name /, "name"],
  [/^\S+ already has a Pulsar named /, "name"],
  [/^invalid schedule /, "schedule"],
  [/^the schedule .* never comes again/, "schedule"],
  [/^unknown model /, "model"],
  [/^a claude Pulsar on \S+ cannot modify:/, "model"],
  [/^--model and --max-turns are only for a claude Pulsar/, "model"],
  [/^empty (command|prompt):/, "text"],
  [/^\S+ has no repository on GitHub: a Pulsar that may modify /, "modify"],
  [/^invalid maximum duration /, "timeout"],
  [/^invalid number of turns /, "max_turns"],
];

/** The field of the form a refusal of the CLI is about; null when it is about none, such as a missing Proto. */
export function pulsarField(message: string): PulsarField | null {
  return FIELD_MESSAGES.find(([pattern]) => pattern.test(message))?.[1] ?? null;
}
