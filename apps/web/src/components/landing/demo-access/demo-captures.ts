/**
 * The captures the demo page shows (owner's direction of 2026-12-20): only screens a visitor can
 * reproduce on the demonstrator in a few minutes. Nothing that needs a connected account (the
 * demonstrator links none: mail, calendar, contacts, files, SMS, the dashboard's agenda), nothing
 * learnt over weeks (habits, the portrait), no administration.
 *
 * Each capture names the capability the demonstrator must publish as enabled
 * (`capabilities.items.<key>`, relayed with its link); `null` is a screen every instance has.
 * The page filters at run time, so an operator who switches a capability on or off on the
 * demonstrator changes the mosaic without a release.
 */

import type { PublicCapabilities } from '@/lib/demo-capabilities';
import type { APPLICATION_VIEWS } from '@/lib/landing/captures';

/** A view of the landing's application captures. */
export type ApplicationViewKey = (typeof APPLICATION_VIEWS)[number]['key'];

/** One capture of the mosaic and what must be on for it to be shown. */
export interface DemoCapture {
  readonly view: ApplicationViewKey;
  /** The capability that must be enabled; null for a screen every instance has. */
  readonly requires: string | null;
}

/** In the order a visitor discovers LIA: the chat, the memory, then the rooms. */
export const DEMO_CAPTURES: readonly DemoCapture[] = [
  { view: 'chat_selection', requires: null },
  { view: 'memory', requires: 'memory' },
  { view: 'memory_library', requires: 'memory' },
  { view: 'psyche', requires: 'psyche' },
  { view: 'psyche_evolution', requires: 'psyche' },
  { view: 'workboard', requires: 'workboard' },
  { view: 'workboard_dossier', requires: 'workboard' },
  { view: 'writing', requires: 'writing' },
  { view: 'theatre', requires: 'theatre' },
  { view: 'language_quarter', requires: 'language_quarter' },
  { view: 'focus', requires: 'focus' },
  { view: 'media', requires: 'media' },
  { view: 'media_cinema', requires: 'media' },
  { view: 'radio', requires: 'radio' },
  { view: 'knowledge_library', requires: 'rag_spaces' },
  { view: 'meetings', requires: 'meetings' },
  { view: 'skill', requires: 'skills' },
  { view: 'skills_library', requires: 'skill_library' },
  { view: 'registers', requires: null },
  { view: 'avatar_picker', requires: null },
];

/**
 * The captures the demonstrator offers.
 *
 * @param captures - Captures with their required capability.
 * @param capabilities - What the demonstrator publishes, or null when unknown.
 * @returns The captures every instance has, and those whose capability is published enabled.
 */
export function capturesOffered<T extends { readonly requires: string | null }>(
  captures: readonly T[],
  capabilities: PublicCapabilities | null
): T[] {
  return captures.filter(
    capture => capture.requires === null || capabilities?.[capture.requires]?.enabled === true
  );
}
