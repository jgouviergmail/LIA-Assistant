/**
 * The demonstration of a chat turn is a small machine, tested without a page:
 * what a draft becomes under each of its three answers, and when each moment of
 * a scene is reached.
 */
import { describe, expect, it } from 'vitest';

import {
  answerDraft,
  LOOP_SCENARIO_IDS,
  LOOP_SCENARIOS,
  loopMoments,
  type DraftState,
} from '../demo/loop';

describe('answerDraft', () => {
  it.each<[DraftState, 'confirm' | 'edit' | 'cancel', DraftState]>([
    ['waiting', 'confirm', 'sent'],
    ['waiting', 'edit', 'edited'],
    ['waiting', 'cancel', 'cancelled'],
    ['edited', 'confirm', 'sent'],
    ['edited', 'edit', 'edited'],
    ['edited', 'cancel', 'cancelled'],
    // What is sent is sent, what is cancelled is cancelled: no answer comes after.
    ['sent', 'confirm', 'sent'],
    ['sent', 'edit', 'sent'],
    ['sent', 'cancel', 'sent'],
    ['cancelled', 'confirm', 'cancelled'],
    ['cancelled', 'edit', 'cancelled'],
    ['cancelled', 'cancel', 'cancelled'],
  ])('a draft %s answered « %s » is %s', (state, answer, next) => {
    expect(answerDraft(state, answer)).toBe(next);
  });
});

describe('the scenes of the loop', () => {
  it('holds one request that ends on a draft, and requests that only read', () => {
    expect(LOOP_SCENARIO_IDS[0]).toBe('mail');
    expect(LOOP_SCENARIOS.mail.draft).toBe(true);
    for (const id of LOOP_SCENARIO_IDS.filter(other => other !== 'mail'))
      expect(LOOP_SCENARIOS[id].draft).toBe(false);
  });

  it.each(LOOP_SCENARIO_IDS)('gives « %s » a wait for each of its moments', id => {
    const scenario = LOOP_SCENARIOS[id];
    const moments = loopMoments(scenario);

    // The request, the work starting, one tick per source, the result, and the closing of a read.
    expect(moments.result).toBe(2 + scenario.work.length + 1);
    expect(moments.end).toBe(scenario.draft ? moments.result : moments.result + 1);
    expect(moments.delays).toHaveLength(moments.end);
    for (const delay of moments.delays) expect(delay).toBeGreaterThan(0);
  });

  it.each(LOOP_SCENARIO_IDS)('plays « %s » in under five seconds', id => {
    const total = loopMoments(LOOP_SCENARIOS[id]).delays.reduce((sum, delay) => sum + delay, 0);

    expect(total).toBeLessThan(5_000);
  });
});
