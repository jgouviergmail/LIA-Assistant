/**
 * The feed's cards under the days they were ADDED on, in the person's zone (ADR-422).
 *
 * A card shows when the feed met it (owner decision 2026-12-14): its own date travels in its words.
 * The order is the server's (added, then mixed); a day groups the cards that follow each other.
 */
import { dayIn } from '@/lib/workbench/tasks';
import type { Language } from '@/i18n/settings';

import type { FeedCard } from './schemas';
import { formatIn } from './when';

export interface FeedDay {
  /** The day, `YYYY-MM-DD` on the person's wall: a stable key. */
  key: string;
  /** The day as a heading, in the application's language. */
  label: string;
  cards: FeedCard[];
}

/**
 * @param cards - The cards in the server's order.
 * @param zone - The person's zone (the browser's when unknown).
 * @param language - The application's language.
 * @returns The cards grouped under the day each was added on.
 */
export function groupByAddedDay(
  cards: readonly FeedCard[],
  zone: string | undefined,
  language: Language
): FeedDay[] {
  const days: FeedDay[] = [];
  for (const card of cards) {
    const key = dayIn(zone, new Date(card.added_at));
    const last = days[days.length - 1];
    if (last && last.key === key) {
      last.cards.push(card);
    } else {
      const label = formatIn(
        card.added_at,
        { language, zone },
        { weekday: 'long', day: 'numeric', month: 'long' }
      );
      days.push({ key, label, cards: [card] });
    }
  }
  return days;
}
