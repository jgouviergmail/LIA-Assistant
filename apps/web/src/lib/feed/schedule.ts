/**
 * When the open feed reads again (ADR-422): at the update the server announced, never sooner.
 *
 * The server says when its next update is due (`next_refresh_at`); a page that is visible reads
 * then, a page that is hidden reads nothing, and a page that comes back past that instant reads
 * at once. A timer longer than the browser holds is clamped: it wakes, finds the instant not
 * reached, and waits again.
 */

/** The longest a browser timer may wait (2³¹ − 1 ms). */
export const MAX_TIMER_MS = 2_147_483_647;

/**
 * @param nextRefreshAt - The server's next update, or null when it waits for the person.
 * @param nowMs - The present, in epoch milliseconds.
 * @returns How long to wait before reading again (0: now), or null: never by itself.
 */
export function nextReadDelayMs(nextRefreshAt: string | null, nowMs: number): number | null {
  if (!nextRefreshAt) return null;
  const due = Date.parse(nextRefreshAt);
  if (Number.isNaN(due)) return null;
  return Math.min(Math.max(due - nowMs, 0), MAX_TIMER_MS);
}
