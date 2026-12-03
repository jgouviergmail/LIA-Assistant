import { describe, expect, it } from 'vitest';

import { joinSlices } from '@/hooks/useMediaWorklist';
import type { Worklist, WorklistItem } from '@/types/media-stream';

function item(id: number): WorklistItem {
  return {
    ref: { kind: 'movie', tmdb_id: id },
    title: `Work ${id}`,
    original_title: null,
    release_date: null,
    poster_url: null,
    added_at: '2026-12-01T10:00:00Z',
  };
}

function slice(ids: number[], total: number, offset = 0): Worklist {
  return { items: ids.map(item), total, offset, limit: 100 };
}

describe('the whole list read in two slices', () => {
  it('is not known before its first slice answered', () => {
    expect(joinSlices(null, null, false)).toBeUndefined();
    expect(joinSlices(undefined, slice([3], 3, 2), true)).toBeUndefined();
  });

  it('is its first slice when the list holds no more', () => {
    const first = slice([1, 2], 2);
    expect(joinSlices(first, null, false)).toBe(first.items);
  });

  it('waits for the second slice it needs, never drawn half', () => {
    expect(joinSlices(slice([1, 2], 3), null, true)).toBeUndefined();
  });

  it('joins both slices in the list’s order', () => {
    const joined = joinSlices(slice([1, 2], 3), slice([3], 3, 2), true);
    expect(joined?.map(work => work.ref.tmdb_id)).toEqual([1, 2, 3]);
  });
});
