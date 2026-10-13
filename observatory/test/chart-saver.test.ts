import { describe, expect, it } from "vitest";
import { openSaver, SAVE_DELAY_MS, type SaverCommand, type SaverEvent, type SaverModel, stepSaver } from "../src/lib/chart-saver.ts";

// The saving of a Chart in its editor, as a machine of events and commands: what it asks the editor to do is all a
// test looks at.

const DISK = '{"type":"excalidraw","elements":[]}';
const DIGEST = "a".repeat(64);

/** Runs the events from a Chart just read, and gives the last model and every command, in order. */
function run(...events: SaverEvent[]): { model: SaverModel; commands: SaverCommand[] } {
  let model = openSaver(DISK, DIGEST);
  const commands: SaverCommand[] = [];
  for (const event of events) {
    const step = stepSaver(model, event);
    model = step.model;
    commands.push(...step.commands);
  }
  return { model, commands };
}

const writes = (commands: SaverCommand[]) => commands.filter((command) => command.type === "write");
const changed = (content: string): SaverEvent => ({ type: "changed", content });
const delayEnded: SaverEvent = { type: "delay-ended" };

describe("the saving of a Chart", () => {
  it("opens clean, and writes nothing without a change", () => {
    const { model, commands } = run(delayEnded, { type: "flush" });
    expect(model.state).toBe("clean");
    expect(commands).toEqual([]);
  });

  it("writes a change once the delay ends without another, with the SHA-256 it read", () => {
    const { model, commands } = run(changed("one"), delayEnded);
    expect(commands).toEqual([
      { type: "schedule", ms: SAVE_DELAY_MS },
      { type: "show", state: "dirty", error: null },
      { type: "write", content: "one", expect: DIGEST },
      { type: "show", state: "saving", error: null },
    ]);
    expect(model.state).toBe("saving");
  });

  it("never writes while the owner keeps changing it: each change starts the delay again, the last content alone written", () => {
    const { commands } = run(changed("o"), changed("on"), changed("one"));
    expect(writes(commands)).toEqual([]);
    expect(commands.filter((command) => command.type === "schedule")).toHaveLength(3);
    expect(writes(run(changed("o"), changed("on"), changed("one"), delayEnded).commands)).toEqual([{ type: "write", content: "one", expect: DIGEST }]);
  });

  it("is clean again once written, the next write over the new SHA-256", () => {
    const next = "b".repeat(64);
    const { model, commands } = run(changed("one"), delayEnded, { type: "written", sha256: next }, changed("two"), delayEnded);
    expect(commands).toContainEqual({ type: "show", state: "clean", error: null });
    expect(writes(commands)).toEqual([
      { type: "write", content: "one", expect: DIGEST },
      { type: "write", content: "two", expect: next },
    ]);
    expect(model).toMatchObject({ state: "saving", content: "one", sha256: next });
  });

  it("writes again after the delay what changed during a write, over the file just written", () => {
    const next = "b".repeat(64);
    const during = run(changed("one"), delayEnded, changed("one more"), delayEnded);
    // No second write while the first runs, even when a delay ends.
    expect(writes(during.commands)).toHaveLength(1);
    const after = run(changed("one"), delayEnded, changed("one more"), { type: "written", sha256: next }, delayEnded);
    expect(after.commands).toContainEqual({ type: "show", state: "dirty", error: null });
    expect(writes(after.commands)).toEqual([
      { type: "write", content: "one", expect: DIGEST },
      { type: "write", content: "one more", expect: next },
    ]);
  });

  it("is clean once written when the change during the write came back to what it wrote", () => {
    const { model, commands } = run(changed("one"), delayEnded, changed("two"), changed("one"), { type: "written", sha256: "c".repeat(64) });
    expect(model).toMatchObject({ state: "clean", pending: null, content: "one" });
    expect(commands.at(-1)).toEqual({ type: "show", state: "clean", error: null });
  });

  it("is clean again, the delay cancelled, when a change comes back to what the disk holds", () => {
    const { model, commands } = run(changed("one"), changed(DISK), delayEnded);
    expect(model.state).toBe("clean");
    expect(commands.slice(-2)).toEqual([{ type: "cancel" }, { type: "show", state: "clean", error: null }]);
    expect(writes(commands)).toEqual([]);
  });

  it("writes at once what waits when the page closes", () => {
    const { commands } = run(changed("one"), { type: "flush" });
    expect(commands.slice(-3)).toEqual([
      { type: "cancel" },
      { type: "write", content: "one", expect: DIGEST },
      { type: "show", state: "saving", error: null },
    ]);
  });

  it("keeps a change a write failed to save, with its error, and writes it with the next change, never by itself", () => {
    const failed = run(changed("one"), delayEnded, { type: "write-failed", message: "the server is unreachable" }, delayEnded);
    expect(failed.model).toMatchObject({ state: "dirty", pending: "one", sha256: DIGEST, error: "the server is unreachable" });
    expect(failed.commands).toContainEqual({ type: "show", state: "dirty", error: "the server is unreachable" });
    expect(writes(failed.commands)).toHaveLength(1);
    const again = run(changed("one"), delayEnded, { type: "write-failed", message: "unreachable" }, changed("one!"), delayEnded, {
      type: "written",
      sha256: "d".repeat(64),
    });
    expect(writes(again.commands).at(-1)).toEqual({ type: "write", content: "one!", expect: DIGEST });
    expect(again.model).toMatchObject({ state: "clean", error: null });
  });

  it("keeps the drawing a write refused as too heavy, and writes it again once lightened, or forgets the refusal when undone", () => {
    const refusal = "the Chart would weigh 6.2 MiB, above the ceiling of 5.0 MiB";
    const refused = run(changed("with-image"), delayEnded, { type: "write-failed", message: refusal });
    expect(refused.model).toMatchObject({ state: "dirty", pending: "with-image", content: DISK, error: refusal });
    const lightened = run(changed("with-image"), delayEnded, { type: "write-failed", message: refusal }, changed("smaller"), delayEnded);
    expect(writes(lightened.commands).at(-1)).toEqual({ type: "write", content: "smaller", expect: DIGEST });
    const undone = run(changed("with-image"), delayEnded, { type: "write-failed", message: refusal }, changed(DISK));
    expect(undone.model).toMatchObject({ state: "clean", pending: null, error: null });
    expect(undone.commands.at(-1)).toEqual({ type: "show", state: "clean", error: null });
  });

  it("never writes again a Chart found unreadable on the disk, and keeps what the owner drew", () => {
    const message = "…/flow.excalidraw is unreadable: it holds conflict markers of git (line 4)";
    const { model, commands } = run(
      changed("one"),
      delayEnded,
      { type: "unreadable", message },
      changed("two"),
      delayEnded,
      { type: "flush" },
      { type: "written", sha256: "f".repeat(64) },
      { type: "write-failed", message: "late" },
    );
    expect(writes(commands)).toHaveLength(1);
    expect(model).toMatchObject({ state: "unreadable", pending: "one", writing: null, sha256: DIGEST, error: message, delay: false });
    expect(commands.at(-1)).toEqual({ type: "show", state: "unreadable", error: message });
    // While a delay runs, it is cancelled: no write is to come.
    const waiting = run(changed("one"), { type: "unreadable", message });
    expect(waiting.commands.slice(-2)).toEqual([{ type: "cancel" }, { type: "show", state: "unreadable", error: message }]);
    expect(writes(waiting.commands)).toEqual([]);
  });

  it("ignores an answer that comes for no write", () => {
    const { model, commands } = run({ type: "written", sha256: "e".repeat(64) }, { type: "write-failed", message: "late" });
    expect(model).toEqual(openSaver(DISK, DIGEST));
    expect(commands).toEqual([]);
  });
});
