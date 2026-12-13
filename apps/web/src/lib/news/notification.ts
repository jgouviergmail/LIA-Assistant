import { NOTICE_STREAM } from '@/lib/answer-origins';
import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';

const NEWS_SIGNAL_HISTORY = 512;
export const NEWS_CHANGED = 'news_changed';
const newsSignal = z
  .object({
    type: z.literal(NEWS_CHANGED),
    user_id: z.string().uuid(),
    signal_id: z.string().uuid(),
    observed_at: z.string().datetime({ offset: true }),
  })
  .strict();

/**
 * At most one re-read per spacing, whatever the rate of hints.
 *
 * The first hint of a quiet moment reads at once; those that follow within the spacing make
 * ONE more read, at its end, so no hint is lost and none is read twice. A page that re-read
 * its records on every hint spent the account's whole read budget while a source brought its
 * backlog (measured in production on 2026-12-02: seven sources, 209 articles, about four
 * hundred hints in six minutes, the person's own reads refused).
 */
export class NewsSignalGate {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private waiting: (() => void) | null = null;

  constructor(private readonly spacingMs: number) {}

  /** Read now when the gate is open; else once, when the spacing ends (the latest read). */
  request(read: () => void): void {
    if (this.timer !== null) {
      this.waiting = read;
      return;
    }
    read();
    this.timer = setTimeout(() => {
      this.timer = null;
      const next = this.waiting;
      this.waiting = null;
      if (next) this.request(next);
    }, this.spacingMs);
  }

  /** Forget the span and what waited in it: another account, or no page, reads nothing. */
  dispose(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    this.waiting = null;
  }
}

/** A hint never carries display state; the current account must reread its own records. */
export class NewsSignalInbox {
  private readonly seen = new Set<string>();
  constructor(private readonly owner: string | undefined) {}

  accept(payload: unknown): boolean {
    const signal = tryReadAnswer(newsSignal, payload, { ...NOTICE_STREAM, part: 'news_changed' });
    if (!signal || !this.owner || signal.user_id !== this.owner) return false;
    if (this.seen.has(signal.signal_id)) return false;
    if (this.seen.size >= NEWS_SIGNAL_HISTORY) {
      const first = this.seen.values().next().value;
      if (first) this.seen.delete(first);
    }
    this.seen.add(signal.signal_id);
    return true;
  }
}
