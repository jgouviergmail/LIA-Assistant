/**
 * The watch list writer's two pure rules (lot G): a confirmed save puts a film kept
 * first and takes one out wherever it was; the count a keep is held to is the server's
 * films with the person's last words laid over them, a word the server already holds
 * counting once.
 */
import { describe, expect, it } from 'vitest';
import { keptCount, withSaved } from '../use-watchlist-writer';
import type { WorkRef, WorklistIds } from '@/types/media-stream';
const ref = (tmdb_id: number): WorkRef => ({ kind: 'movie', tmdb_id });

describe('a confirmed save', () => {
  it('puts a film kept first, once, and takes one out wherever it was', () => {
    const ids: WorklistIds = { refs: [3, 2, 1].map(ref), total: 3, maximum: 10 };
    expect(withSaved(ids, ref(9), true).refs.map(item => item.tmdb_id)).toEqual([9, 3, 2, 1]);
    expect(withSaved(ids, ref(1), true).refs.map(item => item.tmdb_id)).toEqual([1, 3, 2]);
    expect(withSaved(ids, ref(2), false).refs.map(item => item.tmdb_id)).toEqual([3, 1]);
    expect(withSaved(ids, ref(7), false).refs.map(item => item.tmdb_id)).toEqual([3, 2, 1]);
    expect(withSaved(ids, ref(9), true).maximum).toBe(ids.maximum);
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
