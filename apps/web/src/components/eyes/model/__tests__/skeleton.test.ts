import { describe, expect, it } from 'vitest';
import { carried, compose, identity, invertRigid, multiply, poseAtRest } from '../matrix';
import { createSkeleton } from '../skeleton';
import { publishedBody } from './published';

const { header } = publishedBody();
const bones = Object.fromEntries(header.bones.map(bone => [bone.name, bone]));
/** Where a bone stands at rest. */
const headOf = (name: string) => [3, 7, 11].map(i => bones[name].rest[i]);
const moved = (
  carrier: Readonly<Float32Array<ArrayBuffer>>,
  [x, y, z]: readonly number[]
): number[] => [0, 1, 2].map(row => carried(carrier, row, x, y, z));

const close = (actual: ArrayLike<number>, expected: ArrayLike<number>, digits = 5) =>
  Array.from(expected).forEach((value, i) => expect(actual[i]).toBeCloseTo(value, digits));

describe('affine transforms', () => {
  it('turns around X first or Y first, as the bone says', () => {
    const pose = poseAtRest();
    pose.set([0, 0, 0, 0.4, 0.7, -0.3]);
    const turn = (axis: 0 | 1 | 2, angle: number) => {
      const single = poseAtRest();
      single[3 + axis] = angle;
      return compose(identity(), single, 'XYZ');
    };
    const [x, y, z] = [turn(0, 0.4), turn(1, 0.7), turn(2, -0.3)];
    const product = (a: typeof x, b: typeof x, c: typeof x) =>
      multiply(identity(), a, multiply(identity(), b, c));
    close(compose(identity(), pose, 'XYZ'), product(z, y, x));
    close(compose(identity(), pose, 'YXZ'), product(z, x, y));
  });

  it('undoes a turn and a move', () => {
    const pose = poseAtRest();
    pose.set([0.3, -1.2, 2, 0.5, -0.8, 1.1]);
    const there = compose(identity(), pose, 'YXZ');
    close(multiply(identity(), there, invertRigid(there)), identity());
  });
});

describe('the bones of a 3D companion', () => {
  it('leaves every part where it was modelled when nothing moves', () => {
    const skeleton = createSkeleton(header);
    const packed = skeleton.solve();
    expect(packed).toHaveLength(header.bones.length * 12);
    for (let i = 0; i < header.bones.length; i += 1)
      close(packed.subarray(i * 12, i * 12 + 12), identity());
  });

  it('turns an arm around its shoulder and carries the hand with it', () => {
    const skeleton = createSkeleton(header);
    const shoulder = headOf('arm.L'),
      hand = headOf('hand.L');
    skeleton.bone('arm.L')[5] = 0.9;
    skeleton.solve();
    close(moved(skeleton.carrier('arm.L'), shoulder), shoulder);
    const now = moved(skeleton.carrier('hand.L'), hand);
    const reach = (a: number[], b: number[]) => Math.hypot(...a.map((v, i) => v - b[i]));
    expect(reach(now, shoulder)).toBeCloseTo(reach(hand, shoulder), 5);
    expect(reach(now, hand)).toBeGreaterThan(0.2);
    close(skeleton.carrier('hand.R'), identity());
  });

  it('stretches a hip from the leg that stands to the body that moved', () => {
    const skeleton = createSkeleton(header);
    skeleton.bone('body')[0] = 0.08;
    skeleton.bone('body')[1] = 0.05;
    skeleton.solve();
    const anchor = header.hipAnchors.L;
    // Its foot end has not left the leg; its other end is exactly where the body took it.
    close(moved(skeleton.carrier('hip.L'), headOf('hip.L')), headOf('hip.L'));
    close(moved(skeleton.carrier('hip.L'), anchor), moved(skeleton.carrier('body'), anchor));
  });

  it('comes back to rest whatever was played', () => {
    const skeleton = createSkeleton(header);
    for (const bone of header.bones) skeleton.bone(bone.name).fill(0.4);
    skeleton.solve();
    skeleton.relax();
    close(skeleton.solve().subarray(24, 36), identity());
  });

  it('says which bone it does not know', () => {
    expect(() => createSkeleton(header).bone('tail')).toThrow('no bone named tail');
  });
});
