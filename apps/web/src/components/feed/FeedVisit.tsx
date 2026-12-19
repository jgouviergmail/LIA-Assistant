'use client';

/**
 * The feed's visit (ADR-422 amendment 2026-12-17): where the person left the feed by a card,
 * held by the dashboard's layout across its routes — the account's alone (another account starts
 * with none), in memory alone (never an address, never the disk: the words searched are the
 * person's).
 *
 * Its readers:
 * - the feed page leaves a point when a card is opened and comes back to it on its return
 *   (`useFeedVisitLeave`, `useFeedReturning`);
 * - a destination's own way back for the item the card opened — a tool's detail, the News
 *   reader, a meeting, a ticket, a settings section — then leads to the feed and CLAIMS the way
 *   back while it shows (`useFeedArrivalReturn`); Media, whose address forgets the item it
 *   opened, says itself when its dialog claims it (`useFeedReturn`);
 * - the frame draws its own way back on the destination while nothing there claims it
 *   (`useFeedFrameReturn`, `FeedReturnControl`): on iOS an installed page and the native shell
 *   have no back of their own.
 *
 * Without the provider every reader answers nothing: a page outside the dashboard keeps its ways.
 */
import { usePathname, useSearchParams } from 'next/navigation';
import {
  createContext,
  Suspense,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { useTranslation } from 'react-i18next';

import { useAuth } from '@/hooks/useAuth';
import type { Language } from '@/i18n/settings';
import {
  arrivalOpen,
  nextPhase,
  type FeedReturnPoint,
  type FeedVisitPhase,
} from '@/lib/feed/return';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

interface Visit {
  point: FeedReturnPoint;
  phase: FeedVisitPhase;
}

interface FeedVisitValue {
  visit: Visit | null;
  /** The item the card opened is the one shown: its address still names it. */
  arrival: boolean;
  /** A page draws its own way back to the feed: the frame draws none. */
  claimed: boolean;
  /** The feed's address, in the page's language. */
  href: string;
  leave: (point: FeedReturnPoint) => void;
  consume: () => void;
  claim: () => () => void;
}

const VisitContext = createContext<FeedVisitValue | null>(null);

/** The way back to the feed a page draws: where it leads and what it says. */
export interface FeedReturn {
  href: string;
  label: string;
}

export function FeedVisitProvider({ lng, children }: { lng: Language; children: ReactNode }) {
  const { user } = useAuth();
  // An account change starts over: no point of the previous account survives it.
  return (
    <OwnedFeedVisit key={user?.id ?? ''} lng={lng}>
      {children}
    </OwnedFeedVisit>
  );
}

/**
 * Tells the visit the address's query. Alone under its own `Suspense`: a static render of a page
 * suspends this, never the dashboard's frame.
 */
function SearchReport({ onSearch }: { onSearch: (search: string) => void }) {
  const search = useSearchParams().toString();
  useLayoutEffect(() => onSearch(search), [search, onSearch]);
  return null;
}

function OwnedFeedVisit({ lng, children }: { lng: Language; children: ReactNode }) {
  const pathname = usePathname();
  const [search, setSearch] = useState('');
  const [visit, setVisit] = useState<Visit | null>(null);
  const [claims, setClaims] = useState(0);
  const [place, setPlace] = useState(pathname);
  if (pathname !== place) {
    // The person moved: the visit follows them, or ends — derived during render, no effect.
    setPlace(pathname);
    if (visit) {
      const phase = nextPhase(visit.phase, visit.point.destination, pathname);
      setVisit(phase === null ? null : { point: visit.point, phase });
    }
  }
  const leave = useCallback((point: FeedReturnPoint) => setVisit({ point, phase: 'leaving' }), []);
  const consume = useCallback(
    () => setVisit(current => (current?.phase === 'returning' ? null : current)),
    []
  );
  const claim = useCallback(() => {
    setClaims(count => count + 1);
    return () => setClaims(count => count - 1);
  }, []);
  const href = buildLocalizedPath('/dashboard/feed', lng);
  const arrival =
    visit?.phase === 'away' &&
    arrivalOpen(visit.point.target, pathname, new URLSearchParams(search));
  const value = useMemo(
    () => ({ visit, arrival, claimed: claims > 0, href, leave, consume, claim }),
    [visit, arrival, claims, href, leave, consume, claim]
  );
  return (
    <VisitContext.Provider value={value}>
      <Suspense fallback={null}>
        <SearchReport onSearch={setSearch} />
      </Suspense>
      {children}
    </VisitContext.Provider>
  );
}

/**
 * Holds the way back for the page while `active`: the frame then draws none. Claimed before the
 * paint, so the frame's control never shows for a frame under the page's own.
 */
function useClaim(value: FeedVisitValue | null, active: boolean): void {
  const claim = value?.claim;
  useLayoutEffect(() => (active && claim ? claim() : undefined), [active, claim]);
}

function useAway(): FeedVisitValue | null {
  const value = useContext(VisitContext);
  return value?.visit?.phase === 'away' ? value : null;
}

function useReturnWords(value: FeedVisitValue | null): FeedReturn | null {
  const { t } = useTranslation();
  return value ? { href: value.href, label: t('feed.return.label') } : null;
}

/**
 * The way back to the feed while the person is in the destination of the card they opened.
 *
 * @param claim - Whether the page draws it now: the frame then draws none.
 */
export function useFeedReturn(claim: boolean): FeedReturn | null {
  const away = useAway();
  useClaim(away, away !== null && claim);
  return useReturnWords(away);
}

/**
 * The way back to the feed while the item the card opened is the one shown (its address still
 * names it): the page's own way back leads there, and claims it.
 */
export function useFeedArrivalReturn(): FeedReturn | null {
  const away = useAway();
  const value = away?.arrival ? away : null;
  useClaim(value, value !== null);
  return useReturnWords(value);
}

/** The frame's way back: while the person is in the card's destination and no page claims it. */
export function useFeedFrameReturn(): FeedReturn | null {
  const away = useAway();
  return useReturnWords(away && !away.claimed ? away : null);
}

/** Leaves a point when a card is opened (none outside the dashboard). */
export function useFeedVisitLeave(): ((point: FeedReturnPoint) => void) | null {
  return useContext(VisitContext)?.leave ?? null;
}

/** The point to come back to, once the person is back on the feed, and its consumption. */
export function useFeedReturning(): { point: FeedReturnPoint; consume: () => void } | null {
  const value = useContext(VisitContext);
  return value?.visit?.phase === 'returning'
    ? { point: value.visit.point, consume: value.consume }
    : null;
}
