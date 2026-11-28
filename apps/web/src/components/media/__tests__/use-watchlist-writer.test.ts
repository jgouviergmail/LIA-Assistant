/**
 * The watch list writer's two pure rules (lot G): a confirmed save puts a film kept
 * first and takes one out wherever it was; the count a keep is held to is the server's
 * films with the person's last words laid over them, a word the server already holds
 * counting once.
 */
import { describe, expect, it } from 'vitest';
import { keptCount, withSaved } from '../use-watchlist-writer';
import { watchlistIds } from './fixtures';

describe('a confirmed save', () => {
  it('puts a film kept first, once, and takes one out wherever it was', () => {
    const ids = watchlistIds({ tmdb_ids: [3, 2, 1] });
    expect(withSaved(ids, 9, true).tmdb_ids).toEqual([9, 3, 2, 1]);
    expect(withSaved(ids, 1, true).tmdb_ids).toEqual([1, 3, 2]);
    expect(withSaved(ids, 2, false).tmdb_ids).toEqual([3, 1]);
    expect(withSaved(ids, 7, false).tmdb_ids).toEqual([3, 2, 1]);
    expect(withSaved(ids, 9, true).watchlist_max).toBe(ids.watchlist_max);
  });
});

describe('the count a keep is held to', () => {
  it('lays the last words over the films the server holds', () => {
    const saved = new Set([1, 2]);
    expect(keptCount(saved, new Map())).toBe(2);
    expect(
      keptCount(
        saved,
        new Map([
          [3, true],
          [1, false],
        ])
      )
    ).toBe(2);
    // A word the server already holds changes nothing.
    expect(
      keptCount(
        saved,
        new Map([
          [2, true],
          [4, false],
        ])
      )
    ).toBe(2);
  });
});
