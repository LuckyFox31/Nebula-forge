// Shared by the server and the interface: the variables of a Proto, its .env, as nebula proto env show --json gives
// them (its format is in nebula proto env --help). Never a value: each one is revealed alone, when asked.

/** A variable of the .env of a Proto: its name, and whether its value is empty. */
export interface ProtoEnvVariable {
  name: string;
  empty: boolean;
}

/** The .env of a Proto, as nebula proto env show --json gives it. */
export interface ProtoEnv {
  proto: string;
  /** The .env at the root of its folder. */
  path: string;
  /** Its SHA-256, for expect; none without it. */
  sha256: string;
  /** Its variables, in the order of the file. */
  variables: ProtoEnvVariable[];
  /** When it last changed, in UTC; null without it. */
  changed: string | null;
  /** Whether a running container of the Proto started before that change: it reads the .env once recreated. */
  restart_needed: boolean;
}

/** The name of a variable, as the CLI accepts it: letters, digits and _, not starting with a digit. */
export const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;

/** The exit status of nebula proto env when the .env changed since it was read, by the session maybe. */
export const ENV_CHANGED_STATUS = 3;

/** How many characters a generated value has, at least, at most and by default: letters and digits. */
export const GENERATED_LENGTH = { min: 16, max: 128, default: 32 } as const;

/** Whether a value fits on the one line of a variable. */
export function isEnvValue(value: string): boolean {
  return !/[\r\n\0]/.test(value);
}

/** The route of the variables of a Proto in the API. */
export function envPath(proto: string): string {
  return `/protos/${encodeURIComponent(proto)}/env`;
}
