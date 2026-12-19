/**
 * The last feed the page read, kept in the browser for the next visit (ADR-422 amendment
 * 2026-12-19): read back whole for its account alone, without the cards the person removed since,
 * with the last visit where the person left it, and never when it no longer reads or has outlived
 * the feed's depth.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FEED_KEPT_STORAGE_PREFIX } from '@/lib/constants';
import { forgetKeptFeed, keepCardRemoved, keepFeed, keepSeen, readKeptFeed } from '@/lib/feed/kept';
import type { FeedCard, FeedResponse } from '@/lib/feed/schemas';

const OWNER = 'a3f1c2d4-0000-4000-8000-000000000001';
const OTHER = 'b7e9d8c6-0000-4000-8000-000000000002';
const NOW = Date.parse('2026-12-19T09:00:00Z');
const DAY = 24 * 60 * 60_000;

function card(itemKey: string, addedAt = '2026-12-19T08:00:00Z'): FeedCard {
  return {
    kind: 'news',
    item_key: itemKey,
    variant: null,
    occurred_at: null,
    title: `Title ${itemKey}`,
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    target: null,
    cost: null,
    added_at: addedAt,
  };
}

function feed(over: Partial<FeedResponse> = {}): FeedResponse {
  return {
    cards: [card('one'), card('two')],
    totals: [{ kind: 'news', status: 'used', total: 2, truncated: false, note: null }],
    built_at: '2026-12-19T08:30:00Z',
    next_refresh_at: '2026-12-19T09:30:00Z',
    seen_at: '2026-12-19T07:00:00Z',
    refresh_minutes: 60,
    depth_days: 7,
    cut: false,
    grounds: { news: 'none' },
    ...over,
  };
}

const titles = (kept: FeedResponse | null) => kept?.cards.map(item => item.item_key) ?? null;

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('the kept feed — whose it is', () => {
  it('reads back what was kept, whole, for the account that kept it', () => {
    const shown = feed();
    keepFeed(OWNER, shown, NOW);

    expect(readKeptFeed(OWNER, NOW + 60_000)).toEqual(shown);
  });

  it('is nobody else’s: another account reads nothing', () => {
    keepFeed(OWNER, feed(), NOW);

    expect(readKeptFeed(OTHER, NOW)).toBeNull();
  });

  it('is gone once forgotten', () => {
    keepFeed(OWNER, feed(), NOW);
    forgetKeptFeed(OWNER);

    expect(readKeptFeed(OWNER, NOW)).toBeNull();
    expect(localStorage.length).toBe(0);
  });
});

describe('the kept feed — what the person did since', () => {
  it('leaves out a card whose removal the server confirmed, and shows it again once put back', () => {
    keepFeed(OWNER, feed(), NOW);

    keepCardRemoved(OWNER, { kind: 'news', item_key: 'one' }, true);
    expect(titles(readKeptFeed(OWNER, NOW))).toEqual(['two']);

    keepCardRemoved(OWNER, { kind: 'news', item_key: 'one' }, false);
    expect(titles(readKeptFeed(OWNER, NOW))).toEqual(['one', 'two']);
  });

  it('keeps a removal over a read that still held the card, until a read no longer holds it', () => {
    keepFeed(OWNER, feed(), NOW);
    keepCardRemoved(OWNER, { kind: 'news', item_key: 'one' }, true);

    // A read that left before the removal landed still holds the card: it stays out.
    keepFeed(OWNER, feed(), NOW + 1_000);
    expect(titles(readKeptFeed(OWNER, NOW))).toEqual(['two']);

    // A read that no longer holds it settles the removal; the card put back elsewhere since and
    // read again is shown.
    keepFeed(OWNER, feed({ cards: [card('two')] }), NOW + 2_000);
    keepFeed(OWNER, feed(), NOW + 3_000);
    expect(titles(readKeptFeed(OWNER, NOW + 3_000))).toEqual(['one', 'two']);
  });

  it('moves the last visit forward to what the page showed, never back', () => {
    keepFeed(OWNER, feed({ seen_at: '2026-12-19T07:00:00Z' }), NOW);

    keepSeen(OWNER, '2026-12-19T08:00:00Z');
    expect(readKeptFeed(OWNER, NOW)?.seen_at).toBe('2026-12-19T08:00:00Z');

    keepSeen(OWNER, '2026-12-19T06:00:00Z');
    expect(readKeptFeed(OWNER, NOW)?.seen_at).toBe('2026-12-19T08:00:00Z');

    // A read that left before the server knew it keeps the later visit too.
    keepFeed(OWNER, feed({ seen_at: '2026-12-19T07:00:00Z' }), NOW + 1_000);
    expect(readKeptFeed(OWNER, NOW)?.seen_at).toBe('2026-12-19T08:00:00Z');
  });

  it('writes nothing when nothing was kept', () => {
    keepCardRemoved(OWNER, { kind: 'news', item_key: 'one' }, true);
    keepSeen(OWNER, '2026-12-19T08:00:00Z');

    expect(localStorage.length).toBe(0);
  });
});

describe('the kept feed — what is never shown', () => {
  it('is not read back past the feed’s depth: nothing in it would still be in the feed', () => {
    keepFeed(OWNER, feed({ depth_days: 1 }), NOW);

    expect(readKeptFeed(OWNER, NOW + DAY - 1)).not.toBeNull();
    expect(readKeptFeed(OWNER, NOW + DAY + 1)).toBeNull();
    expect(localStorage.length).toBe(0);
  });

  it('drops an entry that no longer reads (another build’s shape, a torn write)', () => {
    const key = `${FEED_KEPT_STORAGE_PREFIX}${OWNER}`;
    for (const stored of [
      '{"v":1,"saved_at":0,"feed":{"cards":"no"},"removed":[]}',
      '{"v":0}',
      '{not json',
    ]) {
      localStorage.setItem(key, stored);

      expect(readKeptFeed(OWNER, NOW)).toBeNull();
      expect(localStorage.getItem(key)).toBeNull();
    }
  });

  it('says nothing and throws nothing when the browser refuses its storage', () => {
    keepFeed(OWNER, feed(), NOW);
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });

    expect(readKeptFeed(OWNER, NOW)).toBeNull();
    expect(() => keepFeed(OWNER, feed(), NOW)).not.toThrow();
    expect(() => keepSeen(OWNER, '2026-12-19T08:00:00Z')).not.toThrow();
  });
});
