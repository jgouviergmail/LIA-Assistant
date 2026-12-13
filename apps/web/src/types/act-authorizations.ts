/**
 * The person's grants (ADR-418): « stop asking before this act toward this target ».
 *
 * Mirrors `apps/api/src/domains/agents/authority/schemas.py`. The acts and the target kinds
 * travel as the server names them, with the list of acts the screen offers: the words come
 * from `settings.act_authorizations.acts` and `.target_kinds`.
 */

/** One grant that holds. */
export interface ActAuthorization {
  id: string;
  act: string;
  target_kind: string;
  /** The normalised target: an address, an E.164 line, or `own`. */
  target: string;
  /** `card` (a confirmation card's button) or `settings` (typed here). */
  granted_from: string;
  created_at: string;
}

/** One act a grant may name, and the target kinds it takes. */
export interface ActVocabularyEntry {
  act: string;
  target_kinds: string[];
}

/** The settings page: the operator's switch, the acts, and every grant that holds. */
export interface ActAuthorizationPage {
  enabled: boolean;
  acts: ActVocabularyEntry[];
  grants: ActAuthorization[];
  total: number;
}

/** A grant the person types. */
export interface ActAuthorizationGrant {
  act: string;
  target_kind: string;
  target: string;
}

/** How an act went: done, or refused with the error the screen says. */
export type ActAuthorizationAct = { done: true } | { done: false; error: unknown };
