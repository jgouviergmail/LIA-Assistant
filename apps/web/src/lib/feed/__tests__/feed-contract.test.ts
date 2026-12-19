/**
 * The feed's answer as the server sends it (ADR-411, ADR-422): read whole, a kind the page
 * does not know refusing the answer, a picture it cannot read leaving the card without one.
 */
import { describe, expect, it } from 'vitest';

import { FEED_KINDS, feedResponseSchema } from '@/lib/feed/schemas';
import { peekAnswer } from '@/lib/server-answer';

/** A card exactly as `FeedCard.model_dump(mode="json")` writes it. */
function serverCard(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    kind: 'news',
    item_key: '8f6f0b8c-3a0e-4c5a-9a55-0a4f0f8b2d11', // gitleaks:allow
    variant: null,
    occurred_at: '2026-12-14T08:00:00Z',
    title: 'Un titre',
    excerpt: 'Un aperçu.',
    facts: [{ label_key: 'news', values: { source: 'Le Monde', category: 'science' } }],
    illustration: {
      type: 'news',
      url: null,
      data: {
        ref: { article_id: 'a-1', revision_id: 'r-1', saved_id: null },
        available: true,
      },
    },
    links: [],
    cost: null,
    target: { type: 'news_article', params: { article_id: 'a-1', revision_id: 'r-1' } },
    added_at: '2026-12-14T09:00:00Z',
    ...over,
  };
}

function serverFeed(cards: Record<string, unknown>[]): Record<string, unknown> {
  return {
    cards,
    totals: [
      { kind: 'news', status: 'used', total: 1, truncated: false, note: null },
      { kind: 'stream', status: 'empty', total: 0, truncated: false, note: 'preparing' },
      { kind: 'tv', status: 'empty', total: 0, truncated: false, note: 'preparing' },
    ],
    built_at: '2026-12-14T09:00:00Z',
    next_refresh_at: '2026-12-14T10:00:00Z',
    seen_at: null,
    refresh_minutes: 60,
    depth_days: 14,
    cut: false,
    // Every kind, completed by the server (`FeedPreferences.grounds`).
    grounds: Object.fromEntries(
      FEED_KINDS.map(kind => [kind, kind === 'discussion' ? 'blue' : 'none'])
    ),
  };
}

describe('the feed as the server sends it', () => {
  it('is read whole, its picture typed by its kind', () => {
    const read = peekAnswer(feedResponseSchema, serverFeed([serverCard()]));

    expect(read.read).toBe(true);
    if (!read.read) return;
    expect(read.data.cards[0].illustration).toEqual({
      type: 'news',
      data: { ref: { article_id: 'a-1', revision_id: 'r-1', saved_id: null }, available: true },
    });
    expect(read.data.totals[1].note).toBe('preparing');
    expect(read.data.totals[2].note).toBe('preparing');
  });

  it('reads a fact of a few words and the links a card cites', () => {
    const film = serverCard({
      kind: 'cinema',
      facts: [{ label_key: 'cinema', values: { genres: ['Drame', 'Thriller'], votes: 1234 } }],
      links: [{ label: 'example.org', url: 'https://example.org/a' }],
    });
    const read = peekAnswer(feedResponseSchema, serverFeed([film]));

    expect(read.read).toBe(true);
    if (!read.read) return;
    expect(read.data.cards[0].facts[0].values.genres).toEqual(['Drame', 'Thriller']);
    expect(read.data.cards[0].links).toEqual([
      { label: 'example.org', url: 'https://example.org/a' },
    ]);
    expect(read.data.grounds.discussion).toBe('blue');
  });

  it('refuses a kind the page does not know: the whole answer, never a card in silence', () => {
    const read = peekAnswer(feedResponseSchema, serverFeed([serverCard({ kind: 'fax' })]));

    expect(read.read).toBe(false);
  });

  it('keeps a card whose picture it cannot read, without the picture', () => {
    const odd = serverCard({ illustration: { type: 'weather', url: null, data: {} } });
    const read = peekAnswer(feedResponseSchema, serverFeed([odd]));

    expect(read.read).toBe(true);
    if (read.read) expect(read.data.cards[0].illustration).toBeNull();
  });
});
