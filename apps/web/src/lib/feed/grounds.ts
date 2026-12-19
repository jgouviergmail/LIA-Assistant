/**
 * The ground a card of the feed wears (ADR-422): the one the person chose for its kind in
 * Settings › Feed (owner, 2026-12-14), applied to every card of the kind, those already shown
 * included. A scheduled action that failed wears red whatever its kind's: a state, not a choice.
 *
 * Six light tints, the same in every theme: an identity the person chose, declared to the
 * raw-colour guard. Each tint is a ground over the card and a line around it, a little deeper
 * under the pointer.
 */
import type { FeedCard, FeedGround, FeedGrounds } from './schemas';

/** What each ground draws on a card: its tint, its line, its tint under the pointer. */
export const FEED_GROUND_CLASSES: Readonly<Record<Exclude<FeedGround, 'none'>, string>> = {
  blue: 'border-sky-500/30 bg-sky-500/10 hover:bg-sky-500/15',
  green: 'border-emerald-500/30 bg-emerald-500/10 hover:bg-emerald-500/15',
  red: 'border-red-500/30 bg-red-500/10 hover:bg-red-500/15',
  orange: 'border-orange-500/30 bg-orange-500/10 hover:bg-orange-500/15',
  violet: 'border-violet-500/30 bg-violet-500/10 hover:bg-violet-500/15',
  yellow: 'border-yellow-500/40 bg-yellow-400/15 hover:bg-yellow-400/20',
};

/** A card's own ground when it wears none. */
export const FEED_PLAIN_GROUND = 'bg-card hover:bg-muted/40';

/**
 * @param card - A card of the feed.
 * @param grounds - Each kind's ground, as the person chose.
 * @returns The ground the card wears.
 */
export function cardGround(card: FeedCard, grounds: FeedGrounds): FeedGround {
  if (card.kind === 'routine') {
    const outcome = card.facts.find(fact => fact.label_key === 'routine_outcome')?.values.outcome;
    if (outcome === 'failure') return 'red';
  }
  return grounds[card.kind] ?? 'none';
}

/** @returns The classes a ground draws on a card. */
export function groundClasses(ground: FeedGround): string {
  return ground === 'none' ? FEED_PLAIN_GROUND : FEED_GROUND_CLASSES[ground];
}
