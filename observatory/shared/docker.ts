// Shared by the server and the interface: the disk of Docker, as nebula docker clean --dry-run and
// nebula volume list --json give it (their formats are in their --help), and as the API serves it.
import type { ActivityEntry } from "./activity.ts";

/** What a clean would remove of one kind, as docker system df counts it. */
export interface CleanKind {
  count: number;
  bytes: number;
}

/** The space nebula docker clean would free: never a volume. */
export interface CleanEstimate {
  /** The images no container uses, running or stopped. */
  images: CleanKind;
  /** The stopped containers, and what they wrote. */
  containers: CleanKind;
  /** The build cache no build uses. */
  build_cache: CleanKind;
  /** The bytes of the three. */
  total: number;
}

/** The bytes a clean truly freed, as nebula docker clean --json gives them: what each prune of Docker says. */
export interface CleanResult {
  images: number;
  containers: number;
  build_cache: number;
  /** The bytes of the three: what Activity keeps of the clean (its column freed). */
  freed: number;
}

/** The disk of the server, in bytes: the filesystem Docker writes on, as the metrics read it. */
export interface DiskUse {
  used: number;
  total: number;
}

/**
 * What the page Clean up shows before a clean (GET /api/docker/clean): the space a clean would free, the disk now,
 * null when it cannot be read, and the last cleans that succeeded, newest first, with the bytes each freed.
 */
export interface CleanView {
  estimate: CleanEstimate;
  disk: DiskUse | null;
  cleans: ActivityEntry[];
}

/** How many of the last cleans the page Clean up lists. */
export const LAST_CLEANS = 3;

export interface VolumeContainer {
  name: string;
  /** running, paused or restarting: its volumes cannot be deleted. */
  state: string;
}

/** A volume of Docker, as nebula volume list --json gives it. */
export interface Volume {
  name: string;
  /** Its compose project, the name of the folder of its Proto, which may no longer exist; null without one. */
  proto: string | null;
  /** In bytes; null when Docker cannot tell. */
  size: number | null;
  /** used: a container has it, or its Proto exists; orphan: neither, a purge deletes it. */
  status: "used" | "orphan";
  /** The containers that have it, running or stopped. */
  containers: VolumeContainer[];
}

/** The states of a container that hold its volumes in use, as for the CLI. */
export const RUNNING_STATES: readonly string[] = ["running", "paused", "restarting"];

/** Whether a running container has the volume: the CLI refuses to delete it. */
export function inUse(volume: Volume): boolean {
  return volume.containers.some((container) => RUNNING_STATES.includes(container.state));
}
