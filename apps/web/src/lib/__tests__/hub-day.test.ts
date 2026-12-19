/**
 * The « today » figure stands only beside the total it was read with
 * (owner request 2026-12-18).
 */
import { describe, expect, it } from 'vitest';

import { todayBeside } from '../hub-day';

const KNOWN = { total: 12, today: 3 };

describe('todayBeside', () => {
  it('shows the day beside the hub total it was read with', () => {
    expect(todayBeside(12, KNOWN, false)).toBe(3);
  });

  it('shows a day with nothing as a fact', () => {
    expect(todayBeside(12, { total: 12, today: 0 }, false)).toBe(0);
  });

  it('says nothing beside a search, whose result is another set', () => {
    expect(todayBeside(undefined, KNOWN, true)).toBeUndefined();
    expect(todayBeside(12, KNOWN, true)).toBeUndefined();
  });

  it('says nothing once the section read another total (a deletion since)', () => {
    expect(todayBeside(11, KNOWN, false)).toBeUndefined();
  });

  it('says nothing while the hub has not answered', () => {
    expect(todayBeside(undefined, { total: undefined, today: undefined }, false)).toBeUndefined();
  });
});
