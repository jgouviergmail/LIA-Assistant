'use client';

/**
 * useGuideSearch — what is typed in the user guide's search, and what answers.
 *
 * Answers are read one after the other: the reader opens one, comes back, opens the
 * next. So the search is left in the address (`?q=`) as they leave for an answer, and
 * « back » finds it again. The address is read without `useSearchParams`, which would
 * take the page out of the static render.
 */

import { useMemo, useState, useSyncExternalStore } from 'react';

import type { Language } from '@/i18n/settings';
import { guideHomeHref } from '@/lib/user-guide/links';
import type { GuideOffer } from '@/lib/user-guide/offer';
import { guideSearchIndex, searchGuide, type GuideFinding } from '@/lib/user-guide/search';
import type { GuideHomeView } from '@/lib/user-guide/view';

const PARAMETER = 'q';

/** The longest search: past it, nobody is typing words to look for. */
export const GUIDE_SEARCH_MAX_CHARS = 100;

/** The address is read as the page is drawn; nothing else changes it here. */
const subscribe = () => () => {};

/** The search left in the address; none on another page, the one the reader is leaving. */
function leftInAddress(home: string): string {
  const { pathname, search } = window.location;
  if (pathname !== home) return '';
  return (new URLSearchParams(search).get(PARAMETER) ?? '').slice(0, GUIDE_SEARCH_MAX_CHARS);
}

function writeAddress(query: string): void {
  const url = new URL(window.location.href);
  if (query) url.searchParams.set(PARAMETER, query);
  else url.searchParams.delete(PARAMETER);
  window.history.replaceState(window.history.state, '', url);
}

export interface GuideSearch {
  /** What is typed, as it is typed. */
  query: string;
  setQuery: (query: string) => void;
  /** The chapters that answer; null while nothing typed can be looked for. */
  found: readonly GuideFinding[] | null;
  /** Leave the search in the address, for the way back. */
  leaveInAddress: () => void;
}

export function useGuideSearch(lng: Language, view: GuideHomeView, offer: GuideOffer): GuideSearch {
  const home = guideHomeHref(lng);
  const [typed, setTyped] = useState<string | null>(null);
  const left = useSyncExternalStore(
    subscribe,
    () => leftInAddress(home),
    () => ''
  );
  const query = typed ?? left;

  // The chapters are read at the first letter: most visits look for nothing.
  const searching = query.trim() !== '';
  const index = useMemo(
    () => (searching ? guideSearchIndex(view, offer) : null),
    [searching, view, offer]
  );
  const found = useMemo(() => index && searchGuide(index, query), [index, query]);

  return {
    query,
    setQuery: next => {
      setTyped(next);
      // Typing again lets the search of the last visit go: a reload does not bring it back.
      if (left !== '') writeAddress('');
    },
    found,
    leaveInAddress: () => writeAddress(query),
  };
}
