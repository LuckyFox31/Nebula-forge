// The account of the owner, as GET /api/account serves it to the page Account and the sidebar: the email
// of the owner only (nebula_email, already known for the Guests). No other data of an account exists. The
// page also shows the installed version of Nebula, the one nebula --version prints, and the version
// sudo nebula update would propose, which the Inbox lists too (ADR 0040): the Observatory never updates.

export interface Account {
  /** The email of the owner; null on an Observatory without the Guests set up. */
  email: string | null;
  /** The installed version of Nebula, read from /etc/nebula/version; null where it is not known. */
  version: string | null;
  /** The version sudo nebula update would propose, as the Forge last noted it; null when there is none. */
  available: AvailableVersion | null;
  /**
   * Whether the backups and the alerts are set up, as the Forge noted it; null where it did not (an installation of
   * before the Forge). The Inbox reminds those that are not: the owner sets them up over SSH (ADR 0038).
   */
  base: BaseParts | null;
}

/** The parts of the base the owner may skip at the installation, then set up with sudo nebula configure. */
export interface BaseParts {
  /** Whether the backups are set up (sudo nebula configure backups). */
  backups: boolean;
  /** Whether the alerts on the phone are set up (sudo nebula configure alerts). */
  alerts: boolean;
}

/** A new version of Nebula, installed by the owner alone, over SSH, with sudo nebula update. */
export interface AvailableVersion {
  version: string;
  /** A new major version: it asks for an action of the owner, which sudo nebula update shows before asking. */
  major: boolean;
  /** A pre-version: proposed to a server in a pre-version alone. */
  prerelease: boolean;
  /** Its notes, on GitHub. */
  url: string;
  /** When GitHub was last read for it (ISO 8601); null where the Forge did not say. */
  checkedAt: string | null;
}
