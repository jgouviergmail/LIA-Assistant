/** What a companion keeps of the person: it grows with kindness, and never goes back. */
import { describe, expect, it } from 'vitest';
import {
  closenessOf,
  DEFAULT_LIVELINESS,
  isLiveliness,
  kinder,
  LIVELINESS,
  NEW_BOND,
  readBond,
} from '../liveliness';

describe('the life of a companion', () => {
  it('is one of three, in the middle until the person says otherwise', () => {
    expect(LIVELINESS).toEqual(['discreet', 'lively', 'theatrical']);
    expect(DEFAULT_LIVELINESS).toBe('lively');
    for (const level of LIVELINESS) expect(isLiveliness(level)).toBe(true);
    for (const other of ['wild', '', null, undefined, 2]) expect(isLiveliness(other)).toBe(false);
  });
});

describe('the bond', () => {
  it('goes from a first meeting to an old friend, each caress counting a little less', () => {
    expect(closenessOf(NEW_BOND)).toBe(0);
    let bond = NEW_BOND;
    const steps: number[] = [];
    for (let i = 0; i < 60; i += 1) {
      const before = closenessOf(bond);
      bond = kinder(bond, 3);
      steps.push(closenessOf(bond) - before);
    }
    for (let i = 1; i < steps.length; i += 1) {
      expect(steps[i]).toBeGreaterThan(0);
      expect(steps[i]).toBeLessThan(steps[i - 1]);
    }
    expect(closenessOf(bond)).toBeGreaterThan(0.95);
    expect(closenessOf(bond)).toBeLessThan(1);
  });

  it('bears no grudge, and is never endless', () => {
    const friend = kinder(NEW_BOND, 12);
    expect(kinder(friend, -5)).toEqual(friend);
    const oldest = kinder(friend, 1e9);
    expect(kinder(oldest, 3)).toEqual(oldest);
    expect(Number.isFinite(oldest.kindness)).toBe(true);
  });

  it('is read back as it was, and as a first meeting when it cannot be read', () => {
    expect(readBond({ kindness: 42 })).toEqual({ kindness: 42 });
    for (const unreadable of [
      undefined,
      null,
      7,
      'close',
      {},
      { kindness: NaN },
      { kindness: '9' },
    ])
      expect(readBond(unreadable)).toEqual(NEW_BOND);
  });
});
