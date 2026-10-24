// The page of the repositories and the panel of an installation (ticket #208): what the list shows of each repository
// from what GitHub says alone, and which step the panel shows running while nebula proto install saves its steps.
import { describe, expect, it } from "vitest";
import { INSTALL_STEPS, type InstallStep, type InstallStepName } from "../shared/repositories.ts";
import { panelPhase, reviewSteps, runningPlace, runningSteps } from "../src/lib/install-panel.ts";
import { filterCounts, inFilter, isReady, matching, repositoryKind, stoppedStep } from "../src/lib/repository-kinds.ts";
import { installResult, repository } from "./fake-nebula.ts";

const step = (name: InstallStepName, status: InstallStep["status"], message: string | null = null, error: string | null = null): InstallStep => ({
  name,
  status,
  message,
  error,
});
const statuses = (steps: { status: string }[]) => steps.map((each) => each.status);

describe("the repositories of the list", () => {
  const incomplete = repository({
    name: "kanban",
    status: "proto",
    install: installResult({ proto: "kanban", complete: false, steps: INSTALL_STEPS.map((name, index) => step(name, name === "session" ? "failed" : index > INSTALL_STEPS.indexOf("session") ? "pending" : "done")) }),
  });
  const list = [
    repository({ name: "journal", description: "A notebook in Markdown" }),
    incomplete,
    repository({ name: "shop", status: "proto", install: installResult({ proto: "shop" }) }),
    repository({ name: "blog", status: "proto" }),
    repository({ name: "Old_Site", status: "invalid" }),
    repository({ name: "legacy", status: "archived", archived: true }),
  ];

  it("tells an installation that stopped at a step from a Proto", () => {
    expect(list.map(repositoryKind)).toEqual(["installable", "incomplete", "proto", "proto", "invalid", "archived"]);
    expect(list.filter(isReady).map((each) => each.name)).toEqual(["journal", "kanban"]);
  });

  it("counts each filter, an incomplete installation among those to install", () => {
    expect(filterCounts(list)).toEqual({ all: 6, installable: 2, proto: 2, other: 2 });
    expect(inFilter("incomplete", "proto")).toBe(false);
    expect(inFilter("archived", "other")).toBe(true);
  });

  it("filters by name or description, whatever the case", () => {
    expect(matching(list, "  MARKDOWN ").map((each) => each.name)).toEqual(["journal"]);
    expect(matching(list, "")).toHaveLength(6);
  });

  it("tells the step an installation stopped at", () => {
    expect(stoppedStep(incomplete.install!.steps)).toBe("session");
    expect(stoppedStep([step("clone", "done"), step("folder", "skipped")])).toBe("folder");
    expect(stoppedStep(installResult().steps)).toBeNull();
  });
});

describe("the panel of an installation", () => {
  it("lists the steps before the installation, those of the Blueprint skipped when installed bare", () => {
    expect(reviewSteps(INSTALL_STEPS, false).every((each) => each.status === "pending" && !each.bare)).toBe(true);
    expect(
      reviewSteps(INSTALL_STEPS, true)
        .filter((each) => each.bare)
        .map((each) => each.name),
    ).toEqual(["env", "memory-limit", "previews", "pulsars", "privileged"]);
  });

  it("shows the first step running before the CLI saved anything, then the step after the last ended", () => {
    expect(statuses(runningSteps(INSTALL_STEPS, null, null, null)).slice(0, 2)).toEqual(["running", "pending"]);
    const saved = INSTALL_STEPS.map((name, index) => step(name, index < 3 ? "done" : "pending"));
    const shown = runningSteps(INSTALL_STEPS, null, saved, null);
    expect(statuses(shown).slice(0, 5)).toEqual(["done", "done", "done", "running", "pending"]);
    expect(runningPlace(shown)).toBe(4);
  });

  it("goes past a failed or skipped step: the next one runs", () => {
    const saved = INSTALL_STEPS.map((name, index) => step(name, index < 2 ? "done" : index === 2 ? "failed" : index === 3 ? "skipped" : "pending"));
    expect(statuses(runningSteps(INSTALL_STEPS, null, saved, null)).slice(0, 5)).toEqual(["done", "done", "failed", "skipped", "running"]);
  });

  it("runs a step again with those that waited, never the steps done", () => {
    const before = INSTALL_STEPS.map((name) =>
      name === "session" ? step(name, "failed", null, "could not start") : name === "memory-limit" ? step(name, "skipped", null, "waits for the step session") : step(name, "done", "ok"),
    );
    // Nothing saved yet: the step run again runs.
    expect(runningSteps(INSTALL_STEPS, before, before, "session").find((each) => each.status === "running")?.name).toBe("session");
    // The session done: the step that waited for it runs, even if it is skipped as it was.
    const sessionDone = before.map((each) => (each.name === "session" ? step("session", "done", "started") : each));
    expect(runningSteps(INSTALL_STEPS, before, sessionDone, "session").find((each) => each.status === "running")?.name).toBe("memory-limit");
    const allDone = sessionDone.map((each) => (each.name === "memory-limit" ? step("memory-limit", "done", "set") : each));
    const finished = runningSteps(INSTALL_STEPS, before, allDone, "session");
    expect(finished.some((each) => each.status === "running")).toBe(false);
    expect(runningPlace(finished)).toBe(INSTALL_STEPS.length);
  });

  it("follows the phase of the installation", () => {
    expect(panelPhase(false, null)).toBe("review");
    expect(panelPhase(true, null)).toBe("installing");
    expect(panelPhase(false, installResult())).toBe("done");
    expect(panelPhase(false, installResult({ complete: false }))).toBe("failed");
  });
});
