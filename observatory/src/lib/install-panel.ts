// The panel of an installation on its review screen (spec #195): the steps of nebula proto install in their order, each
// pending, running, done, failed or skipped, before, while and after it runs. While it runs, the Observatory reads the
// installation as the CLI saves it after each step (nebula proto install --progress): the step running is the one after
// the last that ended in this run, the CLI running them in their order. Vue-free, to be tested alone.

import {
  INSTALL_STEPS,
  type InstallResult,
  type InstallStep,
  type InstallStepName,
  type InstallStepStatus,
} from "../../shared/repositories.ts";

/** A step as the panel shows it: running while the installation is on it. */
export type PanelStepStatus = InstallStepStatus | "running";

export interface PanelStep {
  name: InstallStepName;
  status: PanelStepStatus;
  message: string | null;
  error: string | null;
  /** Skipped because the repository is installed without its Blueprint (before the installation). */
  bare: boolean;
}

/** review: nothing ran yet; installing; done: every step; failed: a step failed or waits, the Proto created. */
export type PanelPhase = "review" | "installing" | "done" | "failed";

/** The steps that only do what a Blueprint declares: skipped when the repository is installed without it. */
export const BLUEPRINT_STEPS: readonly InstallStepName[] = ["env", "memory-limit", "previews", "pulsars", "privileged"];

const pending = (name: InstallStepName): InstallStep => ({ name, status: "pending", message: null, error: null });
const shown = (step: InstallStep, status: PanelStepStatus = step.status): PanelStep => ({ ...step, status, bare: false });

/** The steps before the installation: each pending, those of the Blueprint skipped when it is installed bare. */
export function reviewSteps(order: readonly InstallStepName[], bare: boolean): PanelStep[] {
  return order.map((name) => ({ ...pending(name), bare: bare && BLUEPRINT_STEPS.includes(name) }));
}

/**
 * The steps while an installation runs. before: the steps when it started (null for a new installation: each pending);
 * saved: the installation as the CLI saved it last (null before the folder of the Proto exists); retry: the step run
 * again, which runs with those still pending or skipped, or null for a new installation.
 */
export function runningSteps(
  order: readonly InstallStepName[],
  before: InstallStep[] | null,
  saved: InstallStep[] | null,
  retry: InstallStepName | null,
): PanelStep[] {
  const start = order.map((name) => before?.find((step) => step.name === name) ?? pending(name));
  const now = order.map((name, index) => saved?.find((step) => step.name === name) ?? start[index]!);
  const runs = start.map((step) => retry === null || step.name === retry || step.status === "pending" || step.status === "skipped");
  const ended = now.map((step, index) => {
    if (!runs[index]) return false;
    const was = start[index]!;
    return retry === null ? step.status !== "pending" : step.status !== was.status || step.message !== was.message || step.error !== was.error;
  });
  const last = ended.lastIndexOf(true);
  const running = runs.findIndex((runsNow, index) => runsNow && index > last);
  return now.map((step, index) => shown(step, index === running ? "running" : step.status));
}

/** The steps of a result, as the panel shows them. */
export function resultSteps(result: InstallResult): PanelStep[] {
  return result.steps.map((step) => shown(step));
}

/** The phase of the panel: running while the request runs, else from the result, if any. */
export function panelPhase(busy: boolean, result: InstallResult | null): PanelPhase {
  if (busy) return "installing";
  if (!result) return "review";
  return result.complete ? "done" : "failed";
}

/** The place of the step running, from 1, to say "Step 4 / 12"; the last step once none runs. */
export function runningPlace(steps: PanelStep[]): number {
  const index = steps.findIndex((step) => step.status === "running");
  return index < 0 ? steps.length : index + 1;
}

/** The steps of nebula proto install, in their order, as the plan gives them, or as this Observatory knows them. */
export function stepOrder(planSteps: readonly InstallStepName[] | undefined): readonly InstallStepName[] {
  return planSteps && planSteps.length ? planSteps : INSTALL_STEPS;
}
