// What the page of the repositories (spec #195) shows of each repository, of every account (ADR 0035), from what
// GitHub and Nebula already say of it alone (nebula proto repositories): never what it holds, which only the review reads
// (ADR 0033). A Proto whose installation stopped at a step is told apart from the others, to take it up from the list.
// Vue-free, to be tested alone.

import type { InstallStep, InstallStepName, Repository } from "../../shared/repositories.ts";

/** installable; incomplete: a Proto whose installation stopped at a step; proto; invalid: its name cannot be that of a
 * Proto; forbidden: one of Nebula itself; archived. */
export type RepositoryKind = "installable" | "incomplete" | "proto" | "invalid" | "forbidden" | "archived";

/** The filters of the list, each a group of kinds: all, those to install (incomplete ones included), the Protos, the others. */
export const REPOSITORY_FILTERS = ["all", "installable", "proto", "other"] as const;
export type RepositoryFilter = (typeof REPOSITORY_FILTERS)[number];

/** The kind of a repository, from its status and the result of its installation. */
export function repositoryKind(repository: Repository): RepositoryKind {
  if (repository.status === "proto" && repository.install && !repository.install.complete) return "incomplete";
  return repository.status;
}

/** Whether a repository of that kind shows under a filter. */
export function inFilter(kind: RepositoryKind, filter: RepositoryFilter): boolean {
  if (filter === "all") return true;
  if (filter === "installable") return kind === "installable" || kind === "incomplete";
  if (filter === "proto") return kind === "proto";
  return kind === "invalid" || kind === "forbidden" || kind === "archived";
}

/** Whether a repository is ready: to install, or to take up its installation. */
export function isReady(repository: Repository): boolean {
  return inFilter(repositoryKind(repository), "installable");
}

/** How many repositories each filter shows. */
export function filterCounts(repositories: Repository[]): Record<RepositoryFilter, number> {
  const kinds = repositories.map(repositoryKind);
  return Object.fromEntries(REPOSITORY_FILTERS.map((filter) => [filter, kinds.filter((kind) => inFilter(kind, filter)).length])) as Record<
    RepositoryFilter,
    number
  >;
}

/** The route of the review of a repository. */
export function reviewRoute(repository: Repository) {
  return { name: "repositories-review", params: { account: repository.account, repository: repository.name } };
}

/** Those of an account; all of them without one. */
export function ofAccount(repositories: Repository[], account: string | null): Repository[] {
  return account === null ? repositories : repositories.filter((repository) => repository.account === account);
}

/** The repositories whose name or description holds the text typed, whatever its case. */
export function matching(repositories: Repository[], text: string): Repository[] {
  const needle = text.trim().toLowerCase();
  if (!needle) return repositories;
  return repositories.filter((repository) => `${repository.name} ${repository.description ?? ""}`.toLowerCase().includes(needle));
}

/** The step an installation stopped at: the one that failed, else the first not done; null once complete. */
export function stoppedStep(steps: InstallStep[]): InstallStepName | null {
  return (steps.find((step) => step.status === "failed") ?? steps.find((step) => step.status !== "done"))?.name ?? null;
}
