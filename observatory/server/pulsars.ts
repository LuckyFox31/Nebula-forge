import type { CliPulsar, PulsarsState, PulseSummary } from "../shared/pulsars.ts";

/**
 * The Pulsars of a Proto as the API serves them: each with its last Pulse, the first of its own in
 * the Pulses of the Proto, which the CLI lists newest first.
 */
export function withLastPulses(listed: { pulsars: CliPulsar[]; paused: boolean }, pulses: PulseSummary[]): PulsarsState {
  const last = new Map<string, PulseSummary>();
  for (const pulse of pulses) if (!last.has(pulse.pulsar)) last.set(pulse.pulsar, pulse);
  return {
    pulsars: listed.pulsars.map((pulsar) => ({ ...pulsar, lastPulse: last.get(pulsar.name) ?? null })),
    paused: listed.paused,
  };
}
