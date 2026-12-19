/**
 * The « today » figure of a notifications hub section (owner request 2026-12-18).
 *
 * The hub's single read answers, per section, its exact total and how many of its
 * entries are dated on the person's day — both from one statement on the server. The
 * day's figure therefore belongs beside THAT total: never beside a search's result,
 * and never once the section's own read says otherwise (a deletion since), where it
 * would be a claim nobody made.
 */

/** A section's figures as the hub's single read answered them. */
export interface KnownFigures {
  total: number | undefined;
  /** Its entries dated on the person's day, from the same statement as the total. */
  today: number | undefined;
}

/**
 * The day's figure to show beside a section's total, or `undefined` for none.
 *
 * @param shownTotal - The total the section shows now.
 * @param known - The hub's figures for the section.
 * @param searched - Whether a search narrows the section.
 */
export function todayBeside(
  shownTotal: number | undefined,
  known: KnownFigures,
  searched: boolean
): number | undefined {
  return searched || shownTotal !== known.total ? undefined : known.today;
}
