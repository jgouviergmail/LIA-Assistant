/**
 * What the feed page shows of an answer (ADR-422): a card removed on the page leaves its kind's
 * count at once, « More » is offered only while cards of the choice remain undrawn, and the « last
 * visit » milestone stands only BETWEEN cards added since and cards already seen.
 */
import { describe, expect, it } from 'vitest';

import type { FeedCard } from '../schemas';
import { feedCardKey, feedView } from '../view';

function card(kind: FeedCard['kind'], key: string, addedAt: string): FeedCard {
  return {
    kind,
    item_key: key,
    variant: null,
    occurred_at: null,
    title: `${kind} ${key}`,
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: addedAt,
  };
}

const NEWS = card('news', 'n1', '2026-12-14T10:00:00Z');
const MAIL = card('email', 'm1', '2026-12-14T09:00:00Z');
const NEWS_2 = card('news', 'n2', '2026-12-14T08:00:00Z');
const CARDS = [NEWS, MAIL, NEWS_2];

describe('feedView', () => {
  it('leaves a removed card out of the list and out of its kind’s count', () => {
    const view = feedView(CARDS, new Set([feedCardKey(NEWS)]), null, 30, null);

    expect(view.shown).toEqual([MAIL, NEWS_2]);
    expect(view.counts.get('news')).toBe(1);
    expect(view.counts.get('email')).toBe(1);
  });

  it('counts every card of the choice beyond the slice, so « More » has something to draw', () => {
    const view = feedView(CARDS, new Set(), 'news', 1, null);

    expect(view.shown).toEqual([NEWS]);
    expect(view.matching).toBe(2);
  });

  it('places no milestone when every card was added since, nor when none was', () => {
    expect(feedView(CARDS, new Set(), null, 30, '2026-12-14T07:00:00Z').firstSeen).toBeNull();
    expect(feedView(CARDS, new Set(), null, 30, '2026-12-14T10:00:00Z').firstSeen).toBeNull();
    expect(feedView(CARDS, new Set(), null, 30, '2026-12-14T09:30:00Z').firstSeen).toBe(MAIL);
  });

  it('shows only what the search found, and counts the kinds of what it found', () => {
    const found = new Set([feedCardKey(NEWS_2), feedCardKey(MAIL)]);
    const view = feedView(CARDS, new Set(), null, 30, null, found);

    expect(view.shown).toEqual([MAIL, NEWS_2]);
    expect(view.counts.get('news')).toBe(1);
    expect(view.counts.get('email')).toBe(1);
  });

  it('narrows a search to the kind chosen, a removed card staying out', () => {
    const found = new Set(CARDS.map(feedCardKey));
    const view = feedView(CARDS, new Set([feedCardKey(NEWS)]), 'news', 30, null, found);

    expect(view.shown).toEqual([NEWS_2]);
    expect(view.matching).toBe(1);
    expect(view.counts.get('news')).toBe(1);
  });
});
