/** Visible waiting and source ageing use separate clocks; neither is renewed by a poll. */
import { describe, expect, it } from 'vitest';
import { FreshnessClock, VisiblePollBudget, nextPollDelay } from '../stream-clock';

describe('source deadlines', () => {
  it('uses the server delta, irrespective of the device calendar clock, and expires at equality', () => {
    const clock = new FreshnessClock('2026-12-01T10:00:00Z', '2026-12-01T10:00:30Z', 500);
    expect(clock.fresh(500)).toBe(true);
    expect(clock.fresh(30499)).toBe(true);
    expect(clock.fresh(30500)).toBe(false);
    expect(clock.fresh(499)).toBe(false);
  });
  it('never calls an unknown, invalid or already expired source fresh', () => {
    for (const deadline of [null, 'invalid', '2026-12-01T09:00:00Z']) {
      expect(new FreshnessClock('2026-12-01T10:00:00Z', deadline, 1).fresh(1)).toBe(false);
    }
  });
});

describe('visible polling budget', () => {
  it('suspends while hidden without granting a new budget on return', () => {
    const budget = new VisiblePollBudget(60, 1000, true);
    expect(budget.remaining(31000)).toBe(30000);
    budget.visibility(false, 31000);
    expect(budget.remaining(900000)).toBe(30000);
    budget.visibility(true, 900000);
    expect(budget.remaining(929999)).toBe(1);
    expect(budget.remaining(930000)).toBe(0);
  });
  it('counts waiting before the first answer and can only tighten when the server answers', () => {
    const budget = new VisiblePollBudget(60, 0, true);
    budget.limit(20);
    expect(budget.remaining(15000)).toBe(5000);
    budget.limit(60);
    expect(budget.remaining(15000)).toBe(5000);
  });
  it('respects a server delay and remaining budget with bounded backoff and jitter', () => {
    expect(nextPollDelay(2, 0, 0)).toBeGreaterThanOrEqual(2000);
    expect(nextPollDelay(30, 8, 1)).toBeGreaterThanOrEqual(30000);
    expect(nextPollDelay(0, 1000, 1)).toBeLessThanOrEqual(11000);
  });
});
