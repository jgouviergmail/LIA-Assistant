/**
 * What an exercise set's answers earned, read as the server rates them (ADR-396): an exact
 * answer or a translation the coach finds correct is right; a near form (accents, one slip)
 * or a partly correct translation is nearly right; a translation without a verdict yet waits
 * for the coach, and once the set is closed it will never be graded: the coach is asked only
 * while the set is under review. The server stays the authority; these rules only decide what
 * the screen says.
 */
import type { AnswerGrade, DrillAnswer, DrillItem, DrillKind } from '@/types/language';

export type DrillOutcome = 'right' | 'nearly' | 'wrong' | 'awaiting' | 'ungraded';

/** The outcomes in the order a summary states them. */
export const DRILL_OUTCOMES: readonly DrillOutcome[] = [
  'right',
  'nearly',
  'wrong',
  'awaiting',
  'ungraded',
];

const GRADE_OUTCOME: Readonly<Record<AnswerGrade, DrillOutcome>> = {
  exact: 'right',
  close: 'nearly',
  typo: 'nearly',
  wrong: 'wrong',
};
const VERDICT_OUTCOME: Readonly<Record<NonNullable<DrillAnswer['verdict']>, DrillOutcome>> = {
  correct: 'right',
  partial: 'nearly',
  incorrect: 'wrong',
};

/**
 * What one answer earned: its grade, or for a translation the coach's verdict.
 *
 * @param answer - The graded answer.
 * @param closed - Whether the set is closed: a translation without a verdict is then ungraded.
 * @returns Its outcome.
 */
export function drillOutcome(
  answer: Pick<DrillAnswer, 'grade' | 'verdict'>,
  closed: boolean
): DrillOutcome {
  if (answer.grade !== 'pending') return GRADE_OUTCOME[answer.grade];
  if (answer.verdict !== null) return VERDICT_OUTCOME[answer.verdict];
  return closed ? 'ungraded' : 'awaiting';
}

/** How many answers earned each outcome; every answer counted once. */
export function drillTally(
  answers: readonly Pick<DrillAnswer, 'grade' | 'verdict'>[],
  closed: boolean
): Record<DrillOutcome, number> {
  const tally: Record<DrillOutcome, number> = {
    right: 0,
    nearly: 0,
    wrong: 0,
    awaiting: 0,
    ungraded: 0,
  };
  for (const answer of answers) tally[drillOutcome(answer, closed)] += 1;
  return tally;
}

/** A set's items counted by kind, in the order the set first asks each kind. */
export function drillKinds(items: readonly Pick<DrillItem, 'kind'>[]): [DrillKind, number][] {
  const counts = new Map<DrillKind, number>();
  for (const item of items) counts.set(item.kind, (counts.get(item.kind) ?? 0) + 1);
  return [...counts];
}
