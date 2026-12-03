import { describe, expect, it } from 'vitest';
import {
  NEWS_CATEGORIES,
  isNewsCategory,
  newsCategoriesOf,
  newsCategoriesOffered,
  newsCategoryKey,
} from '../categories';

describe('the News categories', () => {
  it('are fourteen, « misc » last: what remains when none of the others fits', () => {
    expect(NEWS_CATEGORIES).toHaveLength(14);
    expect(new Set(NEWS_CATEGORIES).size).toBe(14);
    expect(NEWS_CATEGORIES[0]).toBe('news');
    expect(NEWS_CATEGORIES.at(-1)).toBe('misc');
  });

  it('name themselves by one key each', () => {
    expect(NEWS_CATEGORIES.map(newsCategoryKey)).toEqual(
      NEWS_CATEGORIES.map(category => `news.categories.${category}`)
    );
  });

  it('keep what an address names only when the vocabulary holds it, once, in reading order', () => {
    expect(isNewsCategory('sport')).toBe(true);
    // Advertising is no category: an article judged to be one says so apart.
    expect(isNewsCategory('commercial')).toBe(false);
    expect(newsCategoriesOf(['sport', 'weather', 'news', 'sport', ''])).toEqual(['news', 'sport']);
    expect(newsCategoriesOf([])).toEqual([]);
  });

  it('are offered where the instance files articles and the account did not switch them off', () => {
    const on = { categories_enabled: true };
    expect(newsCategoriesOffered({ labelling: true }, on)).toBe(true);
    expect(newsCategoriesOffered({ labelling: false }, on)).toBe(false);
    expect(newsCategoriesOffered({}, on)).toBe(false);
    expect(newsCategoriesOffered({ labelling: true }, { categories_enabled: false })).toBe(false);
    // Not read yet: nothing is offered on a guess.
    expect(newsCategoriesOffered(undefined, on)).toBe(false);
    expect(newsCategoriesOffered({ labelling: true }, null)).toBe(false);
  });
});
