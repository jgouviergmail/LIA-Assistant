/**
 * The choices the News settings offer for each bounded value: a short list a person picks
 * from, always within the bounds the server publishes, and always holding the value that
 * applies now — an instance may have set one this list does not name.
 */

/** A list's choices inside `[min, max]`, with the current value among them, in order. */
export function offered(
  choices: readonly number[],
  current: number,
  min: number,
  max: number
): number[] {
  const inside = choices.filter(choice => choice >= min && choice <= max);
  return inside.includes(current) ? inside : [...inside, current].sort((a, b) => a - b);
}

/** How often the sources are read, in minutes: a quarter of an hour to a day. */
export const REFRESH_MINUTES = [15, 30, 60, 120, 180, 360, 720, 1440];
/** How long an article stays in the feed, in days. */
export const RETENTION_DAYS = [7, 14, 30, 60, 90, 180, 365];
/** How long a forgotten article's identity is remembered, in days, so it is not read anew. */
export const TOMBSTONE_DAYS = [30, 90, 180, 365];
/** How many subjects a person may follow. */
export const TOPICS_MAX = [5, 10, 20, 50, 100];
/** The shortest time between two automatic checks of the account, in seconds. */
export const SWEEP_SECONDS = [15, 30, 60, 120, 300, 600, 900];
/** The daily allowance, in euros: nothing, then steps a person reads at a glance. */
export const DAILY_EUROS = [0, 0.05, 0.1, 0.25, 0.5, 1, 2, 5];

export type IntervalUnit = 'minutes' | 'hours' | 'days';

/** A duration in minutes in the largest unit that says it whole (90 min stays minutes). */
export function intervalOf(minutes: number): { unit: IntervalUnit; count: number } {
  if (minutes >= 1440 && minutes % 1440 === 0) return { unit: 'days', count: minutes / 1440 };
  if (minutes >= 60 && minutes % 60 === 0) return { unit: 'hours', count: minutes / 60 };
  return { unit: 'minutes', count: minutes };
}
