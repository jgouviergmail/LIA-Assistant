/**
 * Coming back to the feed where the person left it (ADR-422 amendment 2026-12-17).
 *
 * Opening a card leaves a POINT: the card and its neighbours (the first still in the feed is
 * where the page comes back to: a task done since leaves its card), how far from the top of the
 * window the card stood, the kind chosen, the words searched, and the person's last visit as the
 * page marked it (`useFeedSeen` tells the server « seen » when the page is left: a round trip
 * keeps the visit's milestone). The VISIT lasts while the person stays in the card's destination
 * (`originFromPathname`, the dashboard's own door): arriving on the feed from there — the
 * system's back, a page's way back, the header's link — brings the page back to the card; going
 * anywhere else ends it.
 *
 * Kept in memory alone, never in an address or on disk: the words searched are the person's.
 * Pure.
 */
import { fallbackLng } from '@/i18n/settings';
import { originFromPathname } from '@/lib/back-origin';
import { switchLanguageInPath } from '@/utils/i18n-path-utils';

import type { FeedCard, FeedKind } from './schemas';
import { feedCardKey } from './view';

/** The feed's own token in the dashboard's destinations (`lib/dashboard-nav.ts`). */
const FEED_DESTINATION = 'feed';
/** Any base: a card's address is relative, only its path and query are read. */
const RELATIVE_BASE = 'http://feed.invalid';

/** The address a card opened, its language set aside. */
export interface FeedTargetAddress {
  pathname: string;
  params: ReadonlyArray<readonly [string, string]>;
}

/** Where the person left the feed by a card. */
export interface FeedReturnPoint {
  /** The card's identity, then its next and previous neighbours' (`feedCardKey`). */
  anchors: readonly string[];
  /** How far from the top of the window the card stood, in CSS pixels. */
  offset: number;
  /** The kind chosen and the words searched when the card was opened. */
  kind: FeedKind | null;
  query: string;
  /** The person's last visit as the page marked it. */
  seenAt: string | null;
  /** The address the card opened. */
  target: FeedTargetAddress;
  /** The dashboard destination of that address: the visit lasts while the person is there. */
  destination: string;
}

/**
 * Where a visit stands: the card was just opened (the page still on the feed), the person is in
 * its destination, or they are back on the feed and the page has yet to come back to the card.
 */
export type FeedVisitPhase = 'leaving' | 'away' | 'returning';

/** A path without its language prefix, as every language's address names the same page. */
function bare(pathname: string): string {
  return switchLanguageInPath(pathname, fallbackLng);
}

/**
 * @param href - A card's address.
 * @returns Its path (language set aside) and its query.
 */
export function targetAddress(href: string): FeedTargetAddress {
  const url = new URL(href, RELATIVE_BASE);
  return { pathname: bare(url.pathname), params: Array.from(url.searchParams.entries()) };
}

export interface ReturnPointInput {
  card: FeedCard;
  /** The cards on screen, in their order: the card's neighbours are read there. */
  shown: readonly FeedCard[];
  offset: number;
  kind: FeedKind | null;
  query: string;
  seenAt: string | null;
  href: string;
}

/**
 * @returns The point a card leaves, or null when its address is no destination of the
 *   dashboard (nothing to come back from).
 */
export function returnPoint(input: ReturnPointInput): FeedReturnPoint | null {
  const target = targetAddress(input.href);
  const destination = originFromPathname(target.pathname);
  if (destination === null || destination === FEED_DESTINATION) return null;
  const at = input.shown.indexOf(input.card);
  // A card the page no longer draws has no neighbour to stand for it.
  const neighbours =
    at === -1 ? [] : [input.shown[at + 1], at > 0 ? input.shown[at - 1] : undefined];
  return {
    anchors: [input.card, ...neighbours.filter(card => card !== undefined)].map(feedCardKey),
    offset: input.offset,
    kind: input.kind,
    query: input.query,
    seenAt: input.seenAt,
    target,
    destination,
  };
}

/**
 * @param phase - Where the visit stood.
 * @param destination - The card's destination.
 * @param pathname - Where the person is now.
 * @returns The visit's next phase, or null when the person went anywhere else: it ends.
 */
export function nextPhase(
  phase: FeedVisitPhase,
  destination: string,
  pathname: string | null
): FeedVisitPhase | null {
  const reached = originFromPathname(pathname);
  if (reached === destination) return 'away';
  if (reached !== FEED_DESTINATION) return null;
  return phase === 'away' ? 'returning' : phase;
}

/**
 * Whether the item the card opened is still the one shown: the card's path, and every
 * parameter its address named still there with its value (a page adds its own, never loses
 * those while the item stays open).
 */
export function arrivalOpen(
  target: FeedTargetAddress,
  pathname: string | null,
  search: URLSearchParams | null
): boolean {
  if (!pathname || bare(pathname) !== target.pathname) return false;
  return target.params.every(([name, value]) => search?.getAll(name).includes(value) ?? false);
}

/**
 * @param cards - The cards the page holds for the person's choice, in order.
 * @param anchors - The point's card and neighbours.
 * @returns The place of the first of them still there, or -1.
 */
export function anchorIndex(cards: readonly FeedCard[], anchors: readonly string[]): number {
  const keys = cards.map(feedCardKey);
  for (const anchor of anchors) {
    const index = keys.indexOf(anchor);
    if (index !== -1) return index;
  }
  return -1;
}

/**
 * @param index - A card's place, or -1.
 * @param slice - How many cards one slice draws.
 * @returns How many cards to draw so that the card is drawn.
 */
export function sliceReaching(index: number, slice: number): number {
  return Math.max(1, Math.ceil((index + 1) / slice)) * slice;
}
