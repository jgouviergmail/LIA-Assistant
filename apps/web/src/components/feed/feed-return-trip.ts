'use client';

/**
 * The feed's side of a round trip through a card (ADR-422 amendment 2026-12-17): the point the
 * page leaves when a card is opened, and the page brought back to that card on the person's
 * return — the kind and the words as they were left, as many slices drawn as the card's place
 * needs, the card at the height it stood, the keyboard on its link when the trip left it nowhere,
 * and the last visit's milestone where the visit had it.
 */
import { useLayoutEffect, useRef, useState, type MouseEvent, type RefObject } from 'react';

import { FOCUS_KEY_ATTRIBUTE, focusIsLost, focusKey } from '@/hooks/useFocusKeeper';
import { anchorIndex, returnPoint, sliceReaching, type FeedReturnPoint } from '@/lib/feed/return';
import type { FeedCard, FeedKind, FeedResponse } from '@/lib/feed/schemas';
import { foundKeys, searchIndex } from '@/lib/feed/search';
import { feedCardKey, feedView } from '@/lib/feed/view';
import type { WhenContext } from '@/lib/feed/when';

import { useFeedReturning, useFeedVisitLeave } from './FeedVisit';

/** Where the page starts: the point's choice when the person came back to it, else afresh. */
export interface FeedStart {
  /** The point being come back to, or null for a visit of its own. */
  point: FeedReturnPoint | null;
  kind: FeedKind | null;
  query: string;
  limit: number;
}

function startFrom(
  feed: FeedResponse,
  point: FeedReturnPoint | null,
  ctx: WhenContext,
  slice: number
): FeedStart {
  if (!point) return { point, kind: null, query: '', limit: slice };
  // A kind no longer offered is no choice any more, as on the page.
  const offered = feed.totals.some(total => total.kind === point.kind);
  const kind = offered ? point.kind : null;
  const found = foundKeys(searchIndex(feed.cards, ctx), point.query);
  const cards = feedView(feed.cards, new Set(), kind, Infinity, null, found).shown;
  return {
    point,
    kind,
    query: point.query,
    limit: sliceReaching(anchorIndex(cards, point.anchors), slice),
  };
}

/**
 * Read once, when the page's first answer lands: a point not consumed yet is what the page
 * comes back to.
 *
 * @returns Where the page starts, and how to say the point was come back to.
 */
export function useFeedStart(
  feed: FeedResponse,
  ctx: WhenContext,
  slice: number
): FeedStart & { consume: (() => void) | null } {
  const returning = useFeedReturning();
  const [start] = useState(() => startFrom(feed, returning?.point ?? null, ctx, slice));
  return { ...start, consume: returning?.consume ?? null };
}

/** The card a point names, among the drawn ones, or the first neighbour still there. */
function cardNode(
  list: HTMLElement | null,
  point: FeedReturnPoint,
  shown: readonly FeedCard[]
): HTMLElement | null {
  const index = anchorIndex(shown, point.anchors);
  if (!list || index === -1) return null;
  const wanted = focusKey('feed-card', feedCardKey(shown[index]));
  const keyed = list.querySelectorAll<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}]`);
  return Array.from(keyed).find(node => node.getAttribute(FOCUS_KEY_ATTRIBUTE) === wanted) ?? null;
}

/**
 * Brings the page back to the point's card once its cards are drawn, before the paint: at the
 * height the card stood, the keyboard on its link when the trip left it nowhere (a pointer's
 * focus draws no ring). A card gone since, with its neighbours: the top of the feed.
 */
export function useBringBack(
  start: FeedStart & { consume: (() => void) | null },
  list: RefObject<HTMLElement | null>,
  shown: readonly FeedCard[]
): void {
  const done = useRef(false);
  const { point, consume } = start;
  useLayoutEffect(() => {
    if (!point || done.current) return;
    done.current = true;
    consume?.();
    const node = cardNode(list.current, point, shown);
    if (!node) {
      window.scrollTo({ top: 0, behavior: 'instant' });
      return;
    }
    const top = node.getBoundingClientRect().top + window.scrollY - point.offset;
    window.scrollTo({ top: Math.max(0, top), behavior: 'instant' });
    if (focusIsLost()) node.querySelector<HTMLElement>('a[href]')?.focus({ preventScroll: true });
  }, [point, consume, list, shown]);
}

export interface LeaveContext {
  shown: readonly FeedCard[];
  kind: FeedKind | null;
  query: string;
  seenAt: string | null;
}

/**
 * @returns What a card's link does when followed: it leaves the point the page comes back to.
 *   A modified click (a new tab, a new window) leaves the page where it is: no point.
 */
export function useFeedLeave(
  context: LeaveContext
): (card: FeedCard, href: string, event: MouseEvent<HTMLAnchorElement>) => void {
  const leave = useFeedVisitLeave();
  return (card, href, event) => {
    const modified = event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
    if (!leave || modified || event.button !== 0) return;
    const node = event.currentTarget.closest<HTMLElement>(`[${FOCUS_KEY_ATTRIBUTE}]`);
    const point = returnPoint({
      ...context,
      card,
      offset: node?.getBoundingClientRect().top ?? 0,
      href,
    });
    if (point) leave(point);
  };
}
