// How the editor of a Chart saves it (ADR 0034), without React nor a browser: a machine that takes events (a local
// change, the end of the delay, the answer of a write) and gives commands (write with the SHA-256 it read, start or
// cancel the delay, show a state). The editor runs the commands and sends back what happened; the machine alone
// decides when to write, so that it is tested on its own.
//
// Its states are clean (what the editor shows is on the disk), dirty (a change waits for the delay), saving (a write
// runs), conflict (the file changed since it was read: the owner reloads or overwrites) and unreadable (never written).
//
// The session of the Proto writes the same file (ADR 0034): in clean alone, the editor reads it again every few
// seconds and shows what changed, so that the owner sees Claude draw; never in dirty nor saving, which would lose a
// change. A write refused because the file changed since it was read leads to conflict: the owner reloads the file,
// losing the changes, or overwrites it, over what it holds now. Nothing is ever merged.
//
// A Chart found unreadable on the disk (invalid JSON, conflict markers of git) is never written again: its owner, or
// its session, repairs the file itself.

export type SaverState = "clean" | "dirty" | "saving" | "conflict" | "unreadable";

/** How long the editor waits after the last change before it writes: no write while the owner draws. */
export const SAVE_DELAY_MS = 1500;

/** How often the editor reads the file again in clean, to show what the session changed. */
export const READ_INTERVAL_MS = 3000;

/** Why a read runs: the periodic one in clean, or the one a choice of the owner in conflict needs. */
export type ReadPurpose = "poll" | "reload" | "overwrite";

export interface SaverModel {
  state: SaverState;
  /** The content on the disk as the editor last read or wrote it. */
  content: string;
  /** Its SHA-256: what the next write expects. */
  sha256: string;
  /** The content the owner changed, not written yet; null when there is none. */
  pending: string | null;
  /** The content of the write that runs, in saving; null otherwise. */
  writing: string | null;
  /** Why the last write failed, until the next one succeeds; null otherwise. */
  error: string | null;
  /** Whether the delay runs: a delay-ended that comes without it (cancelled since) is ignored. */
  delay: boolean;
  /** The read that runs, and why; null when none does. The answer of any other read is ignored, being out of date. */
  reading: { id: number; purpose: ReadPurpose } | null;
  /** How many reads it asked for: the id of the next one follows. */
  reads: number;
}

export type SaverEvent =
  /** The owner changed the drawing: content is the Chart as the editor would write it now. */
  | { type: "changed"; content: string }
  /** The delay started by the last schedule command ended without being cancelled. */
  | { type: "delay-ended" }
  /** Write now what waits, without the delay: the page is about to close. */
  | { type: "flush" }
  /** The write of the content of writing succeeded: the file now has this SHA-256. */
  | { type: "written"; sha256: string }
  /** The write failed, with its message: nothing was written. */
  | { type: "write-failed"; message: string }
  /** The write was refused because the file changed since it was read (exit status 3 of nebula chart write). */
  | { type: "write-conflict"; message: string }
  /** Time to read the file again: sent every READ_INTERVAL_MS, whatever the state. */
  | { type: "poll" }
  /** The read of this id gave the file as the disk holds it now. */
  | { type: "read"; id: number; content: string; sha256: string }
  /** The read of this id failed, with its message; unreadable when the Chart on the disk is unreadable. */
  | { type: "read-failed"; id: number; message: string; unreadable?: boolean }
  /** In conflict, the owner chose to load the file of the disk, losing the changes. */
  | { type: "reload" }
  /** In conflict, the owner chose to write the changes over the file as the disk holds it now. */
  | { type: "overwrite" }
  /** The Chart on the disk is unreadable, with why (a write refused with it): nothing is ever written again. */
  | { type: "unreadable"; message: string };

export type SaverCommand =
  /** Write the content, only over the file of the SHA-256 expect. */
  | { type: "write"; content: string; expect: string }
  /** Start the delay again, from now: send delay-ended when it ends. */
  | { type: "schedule"; ms: number }
  /** Cancel the delay: no delay-ended is to come. */
  | { type: "cancel" }
  /** Show the state, and the error of the last write, if any. */
  | { type: "show"; state: SaverState; error: string | null }
  /** Read the file of the disk, and send read or read-failed with this id. */
  | { type: "read"; id: number }
  /** Show this content in the editor, in place of the drawing: what the disk holds now. It is no change to write. */
  | { type: "load"; content: string };

export interface SaverStep {
  model: SaverModel;
  commands: SaverCommand[];
}

/** The machine of a Chart just read: clean. */
export function openSaver(content: string, sha256: string): SaverModel {
  return { state: "clean", content, sha256, pending: null, writing: null, error: null, delay: false, reading: null, reads: 0 };
}

/** What the machine does with an event: its next model, and the commands for the editor, in order. */
export function stepSaver(model: SaverModel, event: SaverEvent): SaverStep {
  switch (event.type) {
    case "changed":
      return changed(model, event.content);
    case "delay-ended":
      return model.state === "dirty" && model.delay ? write(model) : stay({ ...model, delay: false });
    case "flush":
      return model.state === "dirty" ? write(model, model.delay ? [{ type: "cancel" }] : []) : stay(model);
    case "written":
      return written(model, event.sha256);
    case "write-failed":
      return writeFailed(model, event.message);
    case "write-conflict":
      return writeConflict(model);
    case "poll":
      return model.state === "clean" && model.reading === null ? read(model, "poll") : stay(model);
    case "read":
      return model.reading?.id === event.id ? readDone(model, event.content, event.sha256) : stay(model);
    case "read-failed":
      return model.reading?.id === event.id ? readFailed(model, event.message, event.unreadable === true) : stay(model);
    case "reload":
      return model.state === "conflict" && model.reading === null ? read(model, "reload") : stay(model);
    case "overwrite":
      return model.state === "conflict" && model.reading === null ? read(model, "overwrite") : stay(model);
    case "unreadable":
      return unreadable(model, event.message);
  }
}

function stay(model: SaverModel): SaverStep {
  return { model, commands: [] };
}

function shown(model: SaverModel, commands: SaverCommand[] = []): SaverStep {
  return { model, commands: [...commands, { type: "show", state: model.state, error: model.error }] };
}

function changed(model: SaverModel, content: string): SaverStep {
  if (model.state === "saving") {
    // Written once the running write ends: the latest content alone.
    return stay({ ...model, pending: content === model.writing ? null : content });
  }
  if (model.state === "conflict") {
    // Kept for an overwrite: the latest content alone, the conflict shown until the owner chooses.
    return stay({ ...model, pending: content });
  }
  if (model.state !== "clean" && model.state !== "dirty") return stay(model);
  // A read that runs would show the file without this change: its answer is ignored.
  model = { ...model, reading: null };
  if (content === model.content) {
    // Back to what the disk holds (an undo, or a change of the view alone): nothing to write, nor any refusal to tell.
    if (model.state === "clean") return stay(model);
    return shown({ ...model, state: "clean", pending: null, error: null, delay: false }, model.delay ? [{ type: "cancel" }] : []);
  }
  const next: SaverModel = { ...model, state: "dirty", pending: content, delay: true };
  const schedule: SaverCommand = { type: "schedule", ms: SAVE_DELAY_MS };
  return model.state === "dirty" && model.error === null ? { model: next, commands: [schedule] } : shown(next, [schedule]);
}

function write(model: SaverModel, before: SaverCommand[] = []): SaverStep {
  const content = model.pending!;
  return shown({ ...model, state: "saving", pending: null, writing: content, delay: false }, [
    ...before,
    { type: "write", content, expect: model.sha256 },
  ]);
}

function written(model: SaverModel, sha256: string): SaverStep {
  if (model.state !== "saving") return stay(model);
  const saved: SaverModel = { ...model, state: "clean", content: model.writing!, sha256, writing: null, error: null };
  if (saved.pending === null || saved.pending === saved.content) return shown({ ...saved, pending: null });
  // Changed while it was written: written again after the delay, over the file just written.
  return shown({ ...saved, state: "dirty", delay: true }, [{ type: "schedule", ms: SAVE_DELAY_MS }]);
}

function writeFailed(model: SaverModel, message: string): SaverStep {
  if (model.state !== "saving") return stay(model);
  // Nothing written: the change waits, and is written with the next change, never again by itself, so that a refusal
  // is not asked over and over.
  return shown({ ...model, state: "dirty", pending: model.pending ?? model.writing, writing: null, error: message });
}

function writeConflict(model: SaverModel): SaverStep {
  if (model.state !== "saving") return stay(model);
  // Nothing written: the latest change waits for the choice of the owner, never written by itself over the file.
  return shown({ ...model, state: "conflict", pending: model.pending ?? model.writing, writing: null, error: null });
}

function read(model: SaverModel, purpose: ReadPurpose): SaverStep {
  const id = model.reads + 1;
  return { model: { ...model, reads: id, reading: { id, purpose } }, commands: [{ type: "read", id }] };
}

function readDone(model: SaverModel, content: string, sha256: string): SaverStep {
  const purpose = model.reading!.purpose;
  const done: SaverModel = { ...model, reading: null };
  if (purpose === "poll") {
    if (done.state !== "clean" || sha256 === done.sha256) return stay(done);
    return { model: { ...done, content, sha256 }, commands: [{ type: "load", content }] };
  }
  if (done.state !== "conflict") return stay(done);
  if (purpose === "reload") {
    return shown({ ...done, state: "clean", content, sha256, pending: null, error: null }, [{ type: "load", content }]);
  }
  // Written over the file as it is now: refused again if it changes before the write.
  return write({ ...done, content, sha256, error: null });
}

function readFailed(model: SaverModel, message: string, unreadableFile: boolean): SaverStep {
  const done: SaverModel = { ...model, reading: null };
  // Unreadable on the disk, whatever the read was for: never written again.
  if (unreadableFile) return unreadable(done, message);
  // A periodic read that fails is tried again at the next one; a choice of the owner shows why it failed.
  if (model.reading!.purpose === "poll" || done.state !== "conflict") return stay(done);
  return shown({ ...done, error: message });
}

function unreadable(model: SaverModel, message: string): SaverStep {
  if (model.state === "unreadable") return stay(model);
  // What the owner changed stays in the editor, never written: no write is to come, nor any delay.
  return shown(
    { ...model, state: "unreadable", pending: model.pending ?? model.writing, writing: null, error: message, delay: false },
    model.delay ? [{ type: "cancel" }] : [],
  );
}
