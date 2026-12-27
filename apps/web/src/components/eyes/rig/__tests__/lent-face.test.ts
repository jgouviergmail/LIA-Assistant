/**
 * The face the rig lends (ADR-426): a scene played over the body wears an expression of its own,
 * and the page's comes back with everything the page said meanwhile. One clock serves the rig's
 * little scenes and the theatre's: a turn that is taken is spent.
 */
import { describe, expect, it, vi } from 'vitest';

import { createLifeRandom } from '@/components/eyes/rig/life';
import { NEUTRAL_CONTEXT } from '@/components/eyes/rig/direction';
import { resolvePose } from '@/components/eyes/rig/poses';
import { createEyeRig, type EyeRig, type RigPose } from '@/components/eyes/rig/runtime';
import { createSketchClock } from '@/components/eyes/rig/sketches';
import type { EyeExpression } from '@/components/eyes/expression-engine';

const poseOf = (expression: EyeExpression): RigPose => ({
  expression,
  styleId: 'billes',
  family: 'calm',
});
function run(rig: EyeRig, seconds: number, each?: () => void) {
  for (let frame = 0; frame < (seconds * 1000) / 16; frame += 1) {
    rig.step(16);
    each?.();
  }
}
/** How far the mouth stands from where an expression puts it. */
const away = (rig: EyeRig, expression: EyeExpression) =>
  Math.abs(rig.values().mouthCurve - resolvePose(expression, 'billes').mouthCurve);

describe('a face lent to a scene', () => {
  it('wears what the scene asks, then the last thing the page asked', () => {
    const rig = createEyeRig({ initial: poseOf('neutral') });
    run(rig, 1);
    rig.lendFace('joy');
    run(rig, 1.5);
    expect(away(rig, 'joy')).toBeLessThan(0.1);
    expect(away(rig, 'sad')).toBeGreaterThan(0.3);
    // the page speaks while the scene plays: it is kept for later, and told as it is
    rig.setPose(poseOf('sad'));
    run(rig, 1);
    expect(away(rig, 'joy')).toBeLessThan(0.1);
    expect(rig.situation().expression).toBe('sad');
    rig.lendFace(null);
    run(rig, 1.5);
    expect(away(rig, 'sad')).toBeLessThan(0.1);
  });

  it('changes nothing when it is given back what it already wears', () => {
    const rig = createEyeRig({ initial: poseOf('joy') });
    run(rig, 2);
    const before = { ...rig.values() };
    rig.lendFace(null);
    expect(rig.values()).toEqual(before);
  });

  it('plays no scene of its own meanwhile, and takes its turn up again afterwards', () => {
    const rig = createEyeRig({
      initial: poseOf('neutral'),
      lifeRandom: createLifeRandom(7),
      sketchClock: createSketchClock(),
    });
    rig.lendFace('neutral');
    let performed = false;
    run(rig, 240, () => {
      performed ||= rig.isPerforming();
    });
    expect(performed).toBe(false);
    expect(rig.sketchClock().restedMs).toBe(0);
    rig.lendFace(null);
    run(rig, 240, () => {
      performed ||= rig.isPerforming();
    });
    expect(performed).toBe(true);
  });
});

describe('a turn that comes', () => {
  const resting = (takeTurn: () => boolean) =>
    createEyeRig({
      initial: poseOf('neutral'),
      lifeRandom: createLifeRandom(11),
      sketchClock: createSketchClock(),
      takeTurn,
    });

  it('is offered once, and spent when someone else plays it', () => {
    const takeTurn = vi.fn(() => true);
    const rig = resting(takeTurn);
    let performed = false;
    run(rig, 400, () => {
      performed ||= rig.isPerforming();
    });
    expect(performed).toBe(false);
    const { played } = rig.sketchClock();
    expect(played).toBeGreaterThan(1);
    // once for each turn, never at every frame
    expect(takeTurn).toHaveBeenCalledTimes(played);
  });

  it('is played by the rig when nobody wants it', () => {
    const takeTurn = vi.fn(() => false);
    const rig = resting(takeTurn);
    let performed = false;
    run(rig, 240, () => {
      performed ||= rig.isPerforming();
    });
    expect(takeTurn).toHaveBeenCalled();
    expect(performed).toBe(true);
  });
});

describe('what the page is doing with the face', () => {
  it('says when it is taken by work, by an answer or by a text one follows', () => {
    const rig = createEyeRig({ initial: poseOf('neutral') });
    expect(rig.situation().taken).toBe(false);
    for (const context of [
      { ...NEUTRAL_CONTEXT, responding: true },
      { ...NEUTRAL_CONTEXT, attending: true },
    ]) {
      rig.setContext(context);
      expect(rig.situation()).toMatchObject({ taken: true, context });
    }
    rig.setContext(NEUTRAL_CONTEXT);
    expect(rig.situation().taken).toBe(false);
  });
});
