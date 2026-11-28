/**
 * Where the practise tab starts when the person came to talk with a character of the quarter.
 *
 * The conversation with them is prepared at once, unless a session of the language is already
 * open: a language holds one open session at a time, so that session comes first and the
 * character waits for the next one, which opens on them once.
 */
import { useState } from 'react';

import type { CatalogueChoice } from './LanguageCatalogue';

export interface EncounterEntry {
  /** What the practise tab offers when no session is shown. */
  choice: CatalogueChoice | null;
  /** The character waiting behind the language's open session, until the next session. */
  waitingFor: string | null;
  /** The person chose something else: whoever waited is let go. */
  choose: (next: CatalogueChoice | null) => void;
  /** A new session: the character who waited comes first, once. */
  startNew: () => void;
}

/**
 * @param npc - The character the person came to talk with, if they came beside one.
 * @param openAtEntry - Whether the language has an open session, once the workspace says so;
 *   only its first answer counts, so a session prepared here never makes anyone wait.
 */
export function useEncounterEntry(
  npc: string | undefined,
  openAtEntry: boolean | undefined
): EncounterEntry {
  const entry: CatalogueChoice | null = npc ? { activity: 'encounter', npc } : null;
  const [choice, setChoice] = useState<CatalogueChoice | null>(entry);
  // Undecided until the first read of the workspace says whether a session was open.
  const [waits, setWaits] = useState<boolean | undefined>(npc ? undefined : false);
  if (waits === undefined && openAtEntry !== undefined) setWaits(openAtEntry);
  return {
    choice,
    waitingFor: waits && npc ? npc : null,
    choose: next => {
      setWaits(false);
      setChoice(next);
    },
    startNew: () => {
      setChoice(waits ? entry : null);
      setWaits(false);
    },
  };
}
