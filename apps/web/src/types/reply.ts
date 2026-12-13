/**
 * A reply to one of LIA's messages (ADR-381 amendment 2026-12-11).
 *
 * The browser names the archived message it answers; only the server reads what it
 * says, so the words a model quotes are never the page's.
 */

/** What a send carries: the archived message, by id. */
export interface ReplyToWire {
  version: 1;
  message_id: string;
}

/** What the composer holds while the person answers a message, and its sent bubble shows. */
export interface ReplyContextDraft {
  /** The archived id of LIA's message. */
  message_id: string;
  /** Its beginning, single-spaced plain text, for the band and the sent bubble. */
  excerpt: string;
}
