/**
 * What the feed page shows of an answer (ADR-422): the cards the person did not just remove, the
 * cards their search found, the kind they chose, a slice of them, and where their last visit
 * falls. Pure.
 */
import type { FeedCard, FeedEntryRef, FeedKind } from './schemas';

/** A card's identity in the feed: its kind and its occurrence. */
export function feedCardKey(card: FeedEntryRef): string {
  return `${card.kind}:${card.item_key}`;
}

export interface FeedView {
  /** How many cards of each kind the feed holds, the removed ones and those the search did not
   * find left out: the kinds' chips follow the search. */
  counts: ReadonlyMap<FeedKind, number>;
  /** The cards drawn: the chosen kind's, up to the slice. */
  shown: FeedCard[];
  /** How many cards the choice holds, the slice aside. */
  matching: number;
  /** The first card the person had already seen, when cards were added since. */
  firstSeen: FeedCard | null;
}

/** How many cards were added after the person's last visit: a prefix, the order being by addition. */
function addedSince(cards: readonly FeedCard[], seenAt: string | null): number {
  if (!seenAt) return 0;
  const seen = Date.parse(seenAt);
  const index = cards.findIndex(card => Date.parse(card.added_at) <= seen);
  return index === -1 ? cards.length : index;
}

/**
 * @param cards - The feed's cards, in the server's order.
 * @param removed - The identities (`feedCardKey`) of the cards removed on this page.
 * @param kind - The kind chosen, or null for all.
 * @param limit - How many cards the page draws.
 * @param seenAt - When the newest card already seen was added, or null on a first visit.
 * @param found - The identities the person's search found (`lib/feed/search.ts`), or null when
 *   nothing is searched.
 * @returns What the page shows.
 */
export function feedView(
  cards: readonly FeedCard[],
  removed: ReadonlySet<string>,
  kind: FeedKind | null,
  limit: number,
  seenAt: string | null,
  found: ReadonlySet<string> | null = null
): FeedView {
  const kept = cards.filter(card => {
    const key = feedCardKey(card);
    return !removed.has(key) && (found === null || found.has(key));
  });
  const counts = new Map<FeedKind, number>();
  for (const card of kept) counts.set(card.kind, (counts.get(card.kind) ?? 0) + 1);
  const chosen = kind ? kept.filter(card => card.kind === kind) : kept;
  const shown = chosen.slice(0, limit);
  const fresh = addedSince(shown, seenAt);
  return {
    counts,
    shown,
    matching: chosen.length,
    firstSeen: fresh > 0 && fresh < shown.length ? shown[fresh] : null,
  };
}
