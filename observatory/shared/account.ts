// The account of the owner, as GET /api/account serves it to the page Account and the sidebar: the email
// of the owner only (nebula_email, already known for the Guests). No other data of an account exists.

export interface Account {
  /** The email of the owner; null on an Observatory without the Guests set up. */
  email: string | null;
}
