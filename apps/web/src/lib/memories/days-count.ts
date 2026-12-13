/**
 * A count of days the person sets themselves, on the memory screen: how long a
 * passing fact waits for a recall (ADR-415), how long the exchange history keeps
 * what was said (ADR-416). The API owns each count and its bounds; this module is
 * how a typed text is read against them.
 */

/** The bounds the API enforces on a count, published because enforced (ADR-184). */
export interface DaysBounds {
  min: number;
  max: number;
}

/**
 * Read what a person typed as a count of days.
 *
 * @returns the count when the text is a whole number within the bounds the API
 * enforces, `null` otherwise: the save is then withheld and the bounds are said.
 */
export function readDaysCount(text: string, bounds: DaysBounds): number | null {
  const trimmed = text.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const days = Number(trimmed);
  return days >= bounds.min && days <= bounds.max ? days : null;
}
