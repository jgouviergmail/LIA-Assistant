/**
 * News hints are read at most once per spacing, whatever their rate.
 *
 * In production on 2026-12-02, seven sources added in six minutes brought 209 articles and
 * about four hundred hints; every hint made the open pages read their News records again,
 * until the account's read budget refused the person's own reads.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { NEWS_SIGNAL_SPACING_MS } from '@/lib/constants';
import { NewsSignalGate } from '../notification';

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe('the gate between News hints and the page’s reads', () => {
  it('reads the first hint of a quiet moment at once', () => {
    const gate = new NewsSignalGate(NEWS_SIGNAL_SPACING_MS);
    const read = vi.fn();
    gate.request(read);
    expect(read).toHaveBeenCalledOnce();
  });

  it('turns a burst into one more read, at the spacing’s end, with the latest reader', () => {
    const gate = new NewsSignalGate(NEWS_SIGNAL_SPACING_MS);
    const first = vi.fn();
    const later = vi.fn();
    gate.request(first);
    for (let hint = 0; hint < 50; hint += 1) gate.request(later);
    expect(first).toHaveBeenCalledOnce();
    expect(later).not.toHaveBeenCalled();
    vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS - 1);
    expect(later).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    // No hint is lost: what arrived during the span is read once it ends.
    expect(later).toHaveBeenCalledOnce();
  });

  it('holds a steady stream of hints to one read per spacing', () => {
    const gate = new NewsSignalGate(NEWS_SIGNAL_SPACING_MS);
    const read = vi.fn();
    const minute = 60_000;
    // A hint every 200 ms for a minute: three hundred hints, as many reads before the gate.
    for (let elapsed = 0; elapsed < minute; elapsed += 200) {
      gate.request(read);
      vi.advanceTimersByTime(200);
    }
    vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS);
    expect(read.mock.calls.length).toBeLessThanOrEqual(minute / NEWS_SIGNAL_SPACING_MS + 1);
    expect(read.mock.calls.length).toBeGreaterThanOrEqual(minute / NEWS_SIGNAL_SPACING_MS);
  });

  it('opens again after a quiet spacing, and reads nothing for nothing', () => {
    const gate = new NewsSignalGate(NEWS_SIGNAL_SPACING_MS);
    const read = vi.fn();
    gate.request(read);
    vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS * 3);
    // No hint came during the span: its end reads nothing.
    expect(read).toHaveBeenCalledOnce();
    gate.request(read);
    expect(read).toHaveBeenCalledTimes(2);
  });

  it('forgets what waited once disposed, and opens at once after', () => {
    const gate = new NewsSignalGate(NEWS_SIGNAL_SPACING_MS);
    const read = vi.fn();
    const abandoned = vi.fn();
    gate.request(read);
    gate.request(abandoned);
    gate.dispose();
    vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS * 2);
    expect(abandoned).not.toHaveBeenCalled();
    gate.request(read);
    expect(read).toHaveBeenCalledTimes(2);
  });
});
