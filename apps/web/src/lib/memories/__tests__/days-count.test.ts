/**
 * What a person typed as a count of days, held to the bounds the API publishes
 * (ADR-184): one reader for every count the memory screen lets them set.
 */

import { describe, expect, it } from 'vitest';

import { readDaysCount } from '../days-count';

const BOUNDS = { min: 1, max: 36500 };

describe('readDaysCount', () => {
  it.each([
    ['180', 180],
    [' 30 ', 30],
    ['1', 1],
    ['36500', 36500],
  ])('reads « %s » as %d days', (typed, days) => {
    expect(readDaysCount(typed, BOUNDS)).toBe(days);
  });

  it.each(['', ' ', '0', '36501', '-5', '12.5', '1e3', '30 days', 'abc'])(
    'refuses « %s »',
    typed => {
      expect(readDaysCount(typed, BOUNDS)).toBeNull();
    }
  );

  it('holds the count to the bounds it is given, not to its own', () => {
    const narrow = { min: 7, max: 90 };
    expect(readDaysCount('6', narrow)).toBeNull();
    expect(readDaysCount('7', narrow)).toBe(7);
    expect(readDaysCount('91', narrow)).toBeNull();
  });
});
