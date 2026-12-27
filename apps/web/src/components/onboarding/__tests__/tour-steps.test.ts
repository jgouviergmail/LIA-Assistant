/**
 * The tour's steps are one table: what counts them, names them or walks them
 * reads it, and a step that describes something the instance does not offer is
 * not in what it gives.
 */
import { describe, expect, it } from 'vitest';

import {
  nearestOffered,
  offeredSteps,
  stepsOfAct,
  TOUR_ACTS,
  TOUR_STEP_IDS,
  TOUR_STEPS,
} from '../tour-steps';
import { configWith, newcomer } from './tour-test-kit';

const ids = (steps: readonly { id: string }[]) => steps.map(step => step.id);

describe('the table of the tour', () => {
  it('names each step once, in the order it is walked', () => {
    expect(ids(TOUR_STEPS)).toEqual([...TOUR_STEP_IDS]);
    expect(new Set(TOUR_STEP_IDS).size).toBe(TOUR_STEP_IDS.length);
  });

  it('never goes back to an earlier act', () => {
    const ranks = TOUR_STEPS.map(step => TOUR_ACTS.indexOf(step.act));
    expect(ranks).toEqual([...ranks].sort((a, b) => a - b));
  });

  it('keeps a step in every act whatever the instance offers', () => {
    const always = TOUR_STEPS.filter(step => step.offered === undefined);
    for (const act of TOUR_ACTS) expect(stepsOfAct(always, act).length).toBeGreaterThan(0);
  });

  it('opens and closes on steps every instance offers', () => {
    expect(TOUR_STEPS[0].offered).toBeUndefined();
    expect(TOUR_STEPS[TOUR_STEPS.length - 1].offered).toBeUndefined();
  });
});

describe('the steps an instance offers an account', () => {
  it('are the whole table where the memory is offered', () => {
    expect(ids(offeredSteps({ config: configWith(), user: newcomer() }))).toEqual([
      ...TOUR_STEP_IDS,
    ]);
  });

  it.each([
    ['the operator switched the memory off', configWith({ memory: false }), newcomer()],
    ['the account switched its own off', configWith(), newcomer({ memory_enabled: false })],
    ['the instance has not answered', null, newcomer()],
  ])('leave the memory out when %s', (_case, config, user) => {
    const steps = offeredSteps({ config, user });
    expect(ids(steps)).toEqual(TOUR_STEP_IDS.filter(id => id !== 'memory'));
  });

  it('are given act by act, in the table’s order', () => {
    const steps = offeredSteps({ config: configWith({ memory: false }), user: newcomer() });
    expect(ids(stepsOfAct(steps, 'understand'))).toEqual(['welcome', 'loop', 'signal']);
    expect(ids(stepsOfAct(steps, 'personalise'))).toEqual(['tone', 'look']);
    expect(ids(stepsOfAct(steps, 'start'))).toEqual(['plan', 'start']);
  });
});

describe('the step a reader stands on', () => {
  const all = offeredSteps({ config: configWith(), user: newcomer() });
  const withoutMemory = offeredSteps({ config: configWith({ memory: false }), user: newcomer() });

  it('is the one asked for while it is offered', () => {
    expect(nearestOffered(all, 'memory').id).toBe('memory');
    expect(nearestOffered(withoutMemory, 'tone').id).toBe('tone');
  });

  it('is the one before it once it is no longer offered', () => {
    expect(nearestOffered(withoutMemory, 'memory').id).toBe('loop');
  });
});
