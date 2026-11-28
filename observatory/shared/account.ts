// The account of the owner, as GET /api/account serves it to the page Account and the sidebar: the email
// of the owner only (nebula_email, already known for the Guests). No other data of an account exists. The
// page also shows the installed version of Nebula, the one nebula --version prints (ADR 0040).

export interface Account {
  /** The email of the owner; null on an Observatory without the Guests set up. */
  email: string | null;
  /** The installed version of Nebula, read from /etc/nebula/version; null where it is not known. */
  version: string | null;
}
