/**
 * The person's vault (ADR-419): the site logins they keep for LIA to sign in with.
 *
 * Mirrors `apps/api/src/domains/vault/schemas.py`. No answer carries a password or an
 * authenticator key, and none of these shapes could: a login comes back as its site, its
 * identifier and whether a key is kept.
 */

/** One kept login, as the server lists it. */
export interface VaultLogin {
  id: string;
  /** The https host it belongs to, lowercase, without « www. ». */
  site: string;
  /** The identifier it signs in with; null when its seals no longer open. */
  username: string | null;
  /** False when its seals no longer open: the person replaces or deletes it. */
  readable: boolean;
  /** Whether the site's authenticator key is kept (A3) — never the key itself. */
  authenticator: boolean;
  created_at: string;
  updated_at: string;
}

/** The vault's page: the operator's switch, the logins, their exact count, the bound. */
export interface VaultPage {
  enabled: boolean;
  logins: VaultLogin[];
  total: number;
  max_logins: number;
}

/** A login the person types. */
export interface VaultLoginKeep {
  site: string;
  username: string;
  password: string;
  /** The site's authenticator key, as it shows it (optional, A3). */
  authenticator_key?: string;
}

/** What the person replaces in a login; its site never changes. */
export interface VaultLoginReplace {
  username?: string;
  password?: string;
  /** A new authenticator key; never sent with `forget_authenticator`. */
  authenticator_key?: string;
  /** Forget the kept authenticator key: LIA types no code. */
  forget_authenticator?: boolean;
}

/** How an act went: done, or refused with the error the screen says. */
export type VaultAct = { done: true } | { done: false; error: unknown };
