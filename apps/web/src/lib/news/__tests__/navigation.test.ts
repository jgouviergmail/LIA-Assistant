import { describe, expect, it } from 'vitest';
import {
  newsArticleHref,
  newsFiltersFrom,
  newsFiltersParams,
  newsPeriodBounds,
  newsSettingsHref,
  newsQueryFor,
  newsQueryHasNarrowing,
} from '../navigation';

const id = '664b37d6-2305-4c7a-b0c1-bc8904aa8f31';
describe('News navigation is identity only', () => {
  it('distinguishes no matching saved item from an empty library, ignoring pagination', () => {
    expect(newsQueryHasNarrowing({ surface: 'saved', read: 'all', cursor: 'next' })).toBe(false);
    expect(newsQueryHasNarrowing({ surface: 'saved', search: 'climate' })).toBe(true);
    expect(newsQueryHasNarrowing({ surface: 'saved', source_ids: [id] })).toBe(true);
    expect(newsQueryHasNarrowing({ since: '2026-12-01T00:00:00.000Z' })).toBe(true);
  });
  it('round trips supported filters without accepting or emitting a private query', () => {
    const filters = newsFiltersFrom(
      new URLSearchParams(`view=topics&source=${id}&read=unread&period=week&search=private`)
    );
    expect(filters.view).toBe('topics');
    expect(filters.source_ids).toEqual([id]);
    expect(filters.read).toBe('unread');
    expect(filters.period).toBe('week');
    expect(newsFiltersParams(filters).toString()).not.toContain('private');
    expect(newsFiltersFrom(newsFiltersParams(filters))).toEqual(filters);
  });
  it('refuses arbitrary URL selectors and incompatible saved reading filters', () => {
    const filters = newsFiltersFrom(
      new URLSearchParams('view=saved&source=//evil.test&read=unread&hidden=true&period=decade')
    );
    expect(filters.source_ids).toEqual([]);
    expect(filters.read).toBe('all');
    expect(filters.hidden).toBe(false);
    expect(filters.period).toBe('all');
  });
  it('carries the categories and the advertising set aside, in the order a reader is offered them', () => {
    const filters = newsFiltersFrom(
      new URLSearchParams('view=categories&category=sport&category=news&category=sport&aside=1')
    );
    expect(filters.view).toBe('categories');
    expect(filters.categories).toEqual(['news', 'sport']);
    expect(filters.set_aside).toBe(true);
    expect(newsFiltersParams(filters).toString()).toBe(
      'view=categories&category=news&category=sport&aside=1'
    );
    expect(newsFiltersFrom(newsFiltersParams(filters))).toEqual(filters);
    expect(newsQueryFor(filters, '', 'Europe/Paris')).toMatchObject({
      surface: 'feed',
      my_categories: true,
      categories: ['news', 'sport'],
      set_aside: true,
    });
  });
  it('refuses a category the vocabulary does not hold, and carries no label into what was kept', () => {
    expect(
      newsFiltersFrom(new URLSearchParams('category=weather&category=sport')).categories
    ).toEqual(['sport']);
    const kept = newsFiltersFrom(new URLSearchParams('view=saved&category=sport&aside=1'));
    expect(kept.categories).toEqual([]);
    expect(kept.set_aside).toBe(false);
    expect(newsQueryFor(kept, '', 'Europe/Paris')).toMatchObject({
      surface: 'saved',
      categories: [],
      my_categories: false,
      set_aside: false,
    });
  });
  it('counts a category, « my categories » and the advertising set aside as narrowing', () => {
    expect(newsQueryHasNarrowing({ categories: ['sport'] })).toBe(true);
    expect(newsQueryHasNarrowing({ my_categories: true })).toBe(true);
    expect(newsQueryHasNarrowing({ set_aside: true })).toBe(true);
    expect(newsQueryHasNarrowing({ categories: [], my_categories: false, set_aside: false })).toBe(
      false
    );
  });
  it('no longer reads the retired selectors: translation, content, order, layout', () => {
    const filters = newsFiltersFrom(
      new URLSearchParams('translation=pending&content=excerpt&order=oldest&layout=compact')
    );
    expect(filters).toEqual(newsFiltersFrom(new URLSearchParams()));
    expect(newsFiltersParams(filters).toString()).toBe('');
    expect(Object.keys(newsQueryFor(filters, '', 'Europe/Paris'))).not.toEqual(
      expect.arrayContaining(['translation', 'content_kind', 'order'])
    );
  });
  it('reads two dates as a custom period, and never keeps dates under a named one', () => {
    const custom = newsFiltersFrom(new URLSearchParams('period=today&from=2026-11-30'));
    expect(custom).toMatchObject({ period: 'custom', from: '2026-11-30', before: '' });
    expect(newsFiltersParams(custom).toString()).toBe('from=2026-11-30');
    expect(newsFiltersFrom(new URLSearchParams('period=custom')).period).toBe('all');
    expect(newsFiltersFrom(new URLSearchParams('from=2026-02-31')).period).toBe('all');
  });
  it('admits only language tags in the source-language URL selector', () => {
    expect(newsFiltersFrom(new URLSearchParams('language=private-topic')).source_language).toBe('');
    expect(newsFiltersFrom(new URLSearchParams('language=EN_us')).source_language).toBe('en-us');
  });
  it('links to an immutable owned revision, or the independent saved identity', () => {
    expect(newsArticleHref('fr', { article_id: id, revision_id: id })).toBe(
      `/fr/dashboard/news/${id}?revision=${id}`
    );
    expect(newsArticleHref('zh', { saved_id: id })).toBe(`/zh/dashboard/news/saved/${id}`);
    expect(newsSettingsHref('en')).toBe('/en/dashboard/settings?section=news');
  });
  it('resolves date bounds in the account calendar, across the repeated autumn hour', () => {
    const filters = newsFiltersFrom(new URLSearchParams('from=2026-10-25&before=2026-10-26'));
    const query = newsQueryFor(filters, 'private', 'Europe/Paris');
    expect(query.since).toBe('2026-10-24T22:00:00.000Z');
    expect(query.until).toBe('2026-10-25T23:00:00.000Z');
    expect(query.search).toBe('private');
    expect(() => newsQueryFor({ ...filters, before: filters.from }, '', 'Europe/Paris')).toThrow();
  });
});

describe('a named period is the account’s calendar, never the device’s', () => {
  // 23:30 in Paris on 1 December is already 2 December in Tokyo, and still 1 December in UTC.
  const now = new Date('2026-12-01T22:30:00Z');
  const bounds = (period: 'today' | 'yesterday' | 'week' | 'all', zone: string) =>
    newsPeriodBounds({ period, from: '', before: '' }, zone, now);

  it('starts today at the zone’s own midnight', () => {
    expect(bounds('today', 'Europe/Paris')).toEqual({
      since: '2026-11-30T23:00:00.000Z',
      until: null,
    });
    expect(bounds('today', 'Asia/Tokyo')).toEqual({
      since: '2026-12-01T15:00:00.000Z',
      until: null,
    });
  });
  it('bounds yesterday on both sides and a week on seven civil days, today included', () => {
    expect(bounds('yesterday', 'Europe/Paris')).toEqual({
      since: '2026-11-29T23:00:00.000Z',
      until: '2026-11-30T23:00:00.000Z',
    });
    expect(bounds('week', 'Europe/Paris')).toEqual({
      since: '2026-11-24T23:00:00.000Z',
      until: null,
    });
    expect(bounds('all', 'Europe/Paris')).toEqual({ since: null, until: null });
  });
  it('counts a day of 25 hours as one day', () => {
    // 26 October 2026 in Paris: the day after the clocks went back.
    const after = new Date('2026-10-26T10:00:00Z');
    expect(
      newsPeriodBounds({ period: 'yesterday', from: '', before: '' }, 'Europe/Paris', after)
    ).toEqual({ since: '2026-10-24T22:00:00.000Z', until: '2026-10-25T23:00:00.000Z' });
  });
});
