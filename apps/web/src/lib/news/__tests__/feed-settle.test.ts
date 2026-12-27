import { describe, expect, it } from 'vitest';
import { chosenNewsCategories, toggledNewsCategories } from '@/lib/news/categories';
import { settleNewsPage } from '@/lib/news/feed-settle';
import type { NewsItem, NewsPageData } from '@/types/news';

const item = (id: string, patch: Partial<NewsItem> = {}): NewsItem => ({
  has_image: false,
  has_source: true,
  id,
  ref: { article_id: id, revision_id: `${id}-r1`, saved_id: null },
  subscription_id: 's',
  source_label: 'Source',
  title: null,
  preview: null,
  figures_to_check: [],
  translation: 'pending',
  published_at: null,
  first_seen_at: '2026-12-02T10:00:00Z',
  content_kind: 'excerpt',
  source_language: null,
  is_read: false,
  updated_since_read: false,
  state_version: 1,
  saved_id: null,
  categories: [],
  commercial: null,
  order_at: '2026-12-02T10:00:00Z',
  ...patch,
});
const page = (items: NewsItem[], patch: Partial<NewsPageData> = {}): NewsPageData => ({
  language: 'fr',
  items,
  total: items.length,
  unread: items.length,
  unsearchable: 0,
  untranslatable: 0,
  unlabelled: items.length,
  set_aside: 0,
  by_source: {},
  by_translation: {},
  snapshot_at: '2026-12-02T10:00:00Z',
  selection_version: 'v1',
  next_cursor: 'shown',
  ...patch,
});
const ready = {
  title: 'Le titre',
  translation: 'ready' as const,
  categories: ['politics' as const],
};

describe('a fresh look at a page being read', () => {
  it('shows at once what became of the same rows, and says nothing moved', () => {
    const shown = page([item('a'), item('b')]);
    const fresh = page([item('a', ready), item('b')], { unlabelled: 1, next_cursor: 'fresh' });
    const settled = settleNewsPage(shown, fresh);
    // The same rows in the same order: the fresh page is the page, counts and cursor with it.
    expect(settled).toEqual({ page: fresh, moved: false });
  });

  it('settles the rows still on screen at their place when the list itself changed', () => {
    const shown = page([item('a'), item('b'), item('gone')]);
    const fresh = page([item('new'), item('b', ready), item('a', ready)], { next_cursor: 'fresh' });
    const settled = settleNewsPage(shown, fresh);
    expect(settled.moved).toBe(true);
    // No row arrives, leaves or changes place under the reader; each reads as it now is.
    expect(settled.page.items.map(row => [row.id, row.translation])).toEqual([
      ['a', 'ready'],
      ['b', 'ready'],
      ['gone', 'pending'],
    ]);
    // The list on screen was not re-read: its counts and its cursor stay its own.
    expect(settled.page.next_cursor).toBe('shown');
    expect(settled.page.total).toBe(3);
  });

  it('reads a reordering as a move, even with the same rows', () => {
    const settled = settleNewsPage(page([item('a'), item('b')]), page([item('b'), item('a')]));
    expect(settled.moved).toBe(true);
    expect(settled.page.items.map(row => row.id)).toEqual(['a', 'b']);
  });
});

describe('the categories « my categories » shows as chosen', () => {
  const favourites = ['politics', 'technology'] as const;

  it('are the favourites while none is named, and the named ones otherwise', () => {
    expect(chosenNewsCategories(true, [], favourites)).toEqual(favourites);
    expect(chosenNewsCategories(true, ['sport'], favourites)).toEqual(['sport']);
    // Another view reads only what the address names.
    expect(chosenNewsCategories(false, [], favourites)).toEqual([]);
  });

  it('names what is chosen once one is toggled, and none when it is the favourites again', () => {
    // One favourite set aside: the other is named.
    expect(toggledNewsCategories(true, [], favourites, 'politics')).toEqual(['technology']);
    // One more: the favourites with it, in the order a reader is offered them.
    expect(toggledNewsCategories(true, [], favourites, 'sport')).toEqual([
      'politics',
      'sport',
      'technology',
    ]);
    // Exactly the favourites, or none left: the view's own selection.
    expect(toggledNewsCategories(true, ['technology'], favourites, 'politics')).toEqual([]);
    expect(toggledNewsCategories(true, ['technology'], favourites, 'technology')).toEqual([]);
    // Elsewhere a toggle is a plain one.
    expect(toggledNewsCategories(false, ['politics'], favourites, 'politics')).toEqual([]);
    expect(toggledNewsCategories(false, [], favourites, 'sport')).toEqual(['sport']);
  });
});
