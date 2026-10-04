// The refusals of the demo nebula CLI (demo/cli.ts, demo/skills.ts, demo/claude-config.ts).

/** A refusal, with the message the real CLI would give: printed after "nebula: error: ", and its exit status. */
export class DemoError extends Error {
  readonly status: number;

  constructor(message: string, status = 1) {
    super(message);
    this.status = status;
  }
}
