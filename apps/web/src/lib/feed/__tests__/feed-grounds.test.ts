/**
 * The ground a card wears (owner, 2026-12-14): the one the person chose for its kind, none when
 * the kind has no choice, and red for a scheduled action that failed whatever its kind's.
 */
import { describe, expect, it } from 'vitest';

import { cardGround, groundClasses } from '../grounds';
import type { FeedCard } from '../schemas';

function card(over: Partial<FeedCard> & Pick<FeedCard, 'kind'>): FeedCard {
  return {
    item_key: 'k-1',
    variant: null,
    occurred_at: null,
    title: 'Title',
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-14T09:00:00Z',
    ...over,
  };
}

const run = (outcome: string) =>
  card({ kind: 'routine', facts: [{ label_key: 'routine_outcome', values: { outcome } }] });

describe('cardGround', () => {
  it('wears the ground the person chose for the kind, none without a choice', () => {
    const grounds = { news: 'green', initiative: 'red' } as const;

    expect(cardGround(card({ kind: 'news' }), grounds)).toBe('green');
    expect(cardGround(card({ kind: 'initiative' }), grounds)).toBe('red');
    expect(cardGround(card({ kind: 'email' }), grounds)).toBe('none');
  });

  it('wears red for a scheduled action that failed, whatever the kind’s ground', () => {
    const grounds = { routine: 'green' } as const;

    expect(cardGround(run('failure'), grounds)).toBe('red');
    expect(cardGround(run('success'), grounds)).toBe('green');
  });

  it('draws the card’s own ground for none, a tint for every colour', () => {
    expect(groundClasses('none')).toContain('bg-card');
    for (const ground of ['blue', 'green', 'red', 'orange', 'violet', 'yellow'] as const) {
      expect(groundClasses(ground), ground).not.toContain('bg-card');
    }
  });
});
