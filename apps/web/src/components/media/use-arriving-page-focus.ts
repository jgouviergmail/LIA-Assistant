'use client';

/**
 * A page of posters that arrives in place of the « Show more » button just pressed takes
 * the keyboard on its first film: the last page asked takes the button away, and the
 * browser leaves the focus on `<body>` (owner rule 2026-11-26: a refresh never loses the
 * focus). Handing it to the list's first film would lose the person's place; the page
 * they asked for is where they were going.
 *
 * Only while the focus is lost (`focusIsLost`): a button still on screen (more pages
 * left) keeps it, and a focus the person moved meanwhile is never taken back.
 */

import { useEffect } from 'react';
import { FOCUS_KEY_ATTRIBUTE, focusIsLost, focusKey } from '@/hooks/useFocusKeeper';

/** @param firstFilm - The TMDB id of the page's first film, once the page is read. */
export function useArrivingPageFocus(firstFilm: number | null): void {
  useEffect(() => {
    if (firstFilm === null || !focusIsLost()) return;
    const key = focusKey('film', String(firstFilm));
    document
      .querySelector<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}="${CSS.escape(key)}"]`)
      ?.focus({ preventScroll: true });
  }, [firstFilm]);
}
