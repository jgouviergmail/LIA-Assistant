/**
 * Searching the feed (ADR-422 amendment 2026-12-17): a card is found by the words it SHOWS — its
 * kind's name, its title, its badges and facts in the application's language, its excerpt and
 * what is reserved about it, the names of the sources it cites — matched by the application's
 * one matcher
 * (`normalizeSearchText`: case, accents and punctuation folded, the words in the order typed,
 * as the FAQ, the settings and the memory searches do).
 *
 * The feed's answer is whole (decision 5), so a search reads nothing: it narrows what the page
 * already holds. A source's address is never searched: the card shows its name. Pure.
 */
import { normalizeSearchText } from '@/lib/utils';

import { cardBadges, cardFacts, cardReserve, cardTitle } from './facts';
import type { FeedCard } from './schemas';
import { feedCardKey } from './view';
import type { WhenContext } from './when';

/**
 * @param card - A card of the feed.
 * @param ctx - The wording context: the words are the page's, in its language.
 * @returns Everything the card says, folded for matching.
 */
function cardWords(card: FeedCard, ctx: WhenContext): string {
  return normalizeSearchText(
    [
      ctx.t(`feed.kinds.${card.kind}`),
      cardTitle(card, ctx),
      ...cardBadges(card, ctx),
      ...cardFacts(card, ctx),
      card.excerpt ?? '',
      cardReserve(card, ctx) ?? '',
      ...card.links.map(link => link.label),
    ].join('\n')
  );
}

/**
 * Every card's words, folded once for the feed on screen: a keystroke then only matches.
 *
 * @param cards - The feed's cards.
 * @param ctx - The wording context.
 * @returns Each card's words by its identity (`feedCardKey`).
 */
export function searchIndex(
  cards: readonly FeedCard[],
  ctx: WhenContext
): ReadonlyMap<string, string> {
  return new Map(cards.map(card => [feedCardKey(card), cardWords(card, ctx)]));
}

/**
 * @param index - The feed's words (`searchIndex`).
 * @param query - What the person typed.
 * @returns The identities (`feedCardKey`) of the cards that say it, or null when nothing was
 *   typed: no search narrows nothing.
 */
export function foundKeys(
  index: ReadonlyMap<string, string>,
  query: string
): ReadonlySet<string> | null {
  const needle = normalizeSearchText(query.trim());
  if (!needle) return null;
  const found = new Set<string>();
  for (const [key, words] of index) if (words.includes(needle)) found.add(key);
  return found;
}
