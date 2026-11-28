import { describe, expect, it } from 'vitest';

import type { DrillAnswer, DrillItem } from '@/types/language';
import { drillKinds, drillOutcome, drillTally } from '../drill';

function answer(overrides: Partial<DrillAnswer> = {}): DrillAnswer {
  return {
    index: 0,
    given: 'sono',
    grade: 'exact',
    verdict: null,
    correction: '',
    explanation: '',
    ...overrides,
  };
}

function item(kind: DrillItem['kind']): DrillItem {
  return {
    kind,
    prompt: 'Complete',
    text: 'Io ___ andato.',
    choices: [],
    answers: ['sono'],
    explanation: '',
    entry_id: null,
  };
}

describe('what one answer of an exercise set earned', () => {
  it('reads a graded answer as the scheduler rates it: exact is right, a near form nearly', () => {
    expect(drillOutcome(answer({ grade: 'exact' }), false)).toBe('right');
    expect(drillOutcome(answer({ grade: 'close' }), false)).toBe('nearly');
    expect(drillOutcome(answer({ grade: 'typo' }), false)).toBe('nearly');
    expect(drillOutcome(answer({ grade: 'wrong' }), false)).toBe('wrong');
  });

  it("reads a translation by the coach's verdict, and as awaited until there is one", () => {
    expect(drillOutcome(answer({ grade: 'pending' }), false)).toBe('awaiting');
    expect(drillOutcome(answer({ grade: 'pending', verdict: 'correct' }), false)).toBe('right');
    expect(drillOutcome(answer({ grade: 'pending', verdict: 'partial' }), false)).toBe('nearly');
    expect(drillOutcome(answer({ grade: 'pending', verdict: 'incorrect' }), false)).toBe('wrong');
  });

  it('reads a translation of a closed set as ungraded: the coach can no longer be asked', () => {
    expect(drillOutcome(answer({ grade: 'pending' }), true)).toBe('ungraded');
    // A verdict given before the close stays what it was.
    expect(drillOutcome(answer({ grade: 'pending', verdict: 'correct' }), true)).toBe('right');
    expect(drillOutcome(answer({ grade: 'exact' }), true)).toBe('right');
  });
});

describe('the count of a graded set', () => {
  it('counts every answer exactly once, under its outcome', () => {
    const answers = [
      answer({ index: 0, grade: 'exact' }),
      answer({ index: 1, grade: 'typo' }),
      answer({ index: 2, grade: 'wrong' }),
      answer({ index: 3, grade: 'pending' }),
      answer({ index: 4, grade: 'pending', verdict: 'correct' }),
    ];

    expect(drillTally(answers, false)).toEqual({
      right: 2,
      nearly: 1,
      wrong: 1,
      awaiting: 1,
      ungraded: 0,
    });
    expect(drillTally(answers, true)).toEqual({
      right: 2,
      nearly: 1,
      wrong: 1,
      awaiting: 0,
      ungraded: 1,
    });
  });

  it('counts nothing for a set never answered', () => {
    expect(drillTally([], false)).toEqual({
      right: 0,
      nearly: 0,
      wrong: 0,
      awaiting: 0,
      ungraded: 0,
    });
  });
});

describe('what a set holds, before it is answered', () => {
  it('counts its items by kind, in the order the set asks them, a kind it lacks left out', () => {
    const kinds = drillKinds([item('reorder'), item('cloze'), item('cloze'), item('translate')]);

    expect(kinds).toEqual([
      ['reorder', 1],
      ['cloze', 2],
      ['translate', 1],
    ]);
  });
});
