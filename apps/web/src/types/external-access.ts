/**
 * External access (spec 2026-11-29, Part 1): a personal key lets the person's own devices —
 * an iPhone Shortcut started by Siri, an ESP32, a web server — talk to LIA in plain text.
 *
 * Mirrors `apps/api/src/domains/external_access/schemas.py`. A level travels as the server
 * names it; the screen draws the three it knows and says any other plainly.
 */

/** The three levels a key may hold, in the order the screen offers them. */
export const EXTERNAL_ACCESS_LEVELS = ['read', 'standard', 'full'] as const;
export type ExternalAccessLevel = (typeof EXTERNAL_ACCESS_LEVELS)[number];

/** One key, as the list shows it: never its secret, never its hash. */
export interface ExternalAccessKey {
  id: string;
  label: string;
  /** The key's first characters (`lak_…`), enough to recognize it. */
  prefix: string;
  level: string;
  concise_answers: boolean;
  created_at: string;
  last_used_at: string | null;
}

/** The settings view: the person's switch, the operator's ceilings, the address, the keys. */
export interface ExternalAccessView {
  enabled: boolean;
  /** The one address a device calls, as the server builds it. */
  rest_url: string;
  keys: ExternalAccessKey[];
  /**
   * The acts a Complete key dispenses on this instance (the server's list, ADR-418's words);
   * empty when the operator switched permissions without asking off: Complete then asks as
   * Standard does.
   */
  full_dispenses: string[];
  /** The seconds a request waits when it names none, and the most it may ask (this instance's). */
  wait_default_seconds: number;
  wait_max_seconds: number;
}

/** A key the person creates. */
export interface ExternalAccessKeyCreate {
  label: string;
  level: ExternalAccessLevel;
  concise_answers: boolean;
}

/** A key just made or rotated: its secret, shown once. */
export interface IssuedExternalAccessKey {
  key: ExternalAccessKey;
  secret: string;
}

/** How an act went: done, or refused with the error the screen says. */
export type ExternalAccessAct = { done: true } | { done: false; error: unknown };
