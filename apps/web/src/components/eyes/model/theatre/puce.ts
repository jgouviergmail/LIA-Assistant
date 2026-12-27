/**
 * Puce, the second actor: an electronic flea, a coral chip on six gold pins with two big eyes
 * and an aerial. She is the hands of those who have none, and the one who laughs at them.
 */
import { compose, identity, poseAtRest, type Matrix } from '../matrix';
import { between, DEGREES, mix, smooth, unit as share } from '../scene/curves';
import type { Place, Stage } from './scene';
import { arc } from './tracks';
import type { Mass } from './weight';

export interface PucePose {
  /** The ground under her legs. */
  readonly at: Place;
  /** Turned, then leaning, to the viewer's right; bowing towards the viewer. */
  readonly yaw?: number;
  readonly lean?: number;
  readonly bow?: number;
  readonly squash?: number;
  readonly look?: readonly [across: number, up: number];
  /** 0 open, 1 shut. */
  readonly lids?: number;
  /** How far her legs spread: 0 standing, 1 in the air. */
  readonly legs?: number;
  readonly scale?: number;
  /** Her place is already this body's own. */
  readonly own?: boolean;
}

/** Written again for each Puce: what is put on it is placed at once. */
const held = poseAtRest(),
  on: Matrix = identity();

const SIZE = 1.28;
/** Height of the middle of the chip, on its legs. */
const BODY = 0.198;

/** She is light, not weightless: her chip turns and leans as a small thing does, her body is a
 * spring, her eyes are quick and her lids quicker. Where she stands is her leap's business. */
const SHELL: Mass = { swings: 6, damped: 0.72 },
  SPRING: Mass = { swings: 9, damped: 0.6 },
  EYES: Mass = { swings: 11, damped: 0.9 },
  LIDS: Mass = { swings: 12, damped: 1 };

/** What her weight makes of what a scene asks of her. */
function weighed(s: Stage, asked: PucePose): PucePose {
  const [across, up] = asked.look ?? [0, 0];
  return {
    ...asked,
    yaw: s.weighed('puce.yaw', asked.yaw ?? 0, SHELL, true),
    lean: s.weighed('puce.lean', asked.lean ?? 0, SHELL),
    bow: s.weighed('puce.bow', asked.bow ?? 0, SHELL),
    squash: s.weighed('puce.squash', asked.squash ?? 1, SPRING),
    look: [s.weighed('puce.across', across, EYES), s.weighed('puce.up', up, EYES)],
    lids: s.weighed('puce.lids', asked.lids ?? 0, LIDS),
  };
}

/** Draws her, and answers where her feet really are: she perches on a body and leans on it, she
 * never goes through it. */
export function puce(s: Stage, asked: PucePose): Place {
  const pose = weighed(s, asked);
  const squash = pose.squash ?? 1,
    scale = pose.scale ?? 1;
  const wanted = pose.own ? pose.at : s.fit(pose.at);
  const tall = scale * SIZE,
    wide = tall / Math.sqrt(squash);
  held.set([
    wanted[0],
    -wanted[2],
    wanted[1],
    (pose.bow ?? 0) * DEGREES,
    (pose.lean ?? 0) * DEGREES,
    (pose.yaw ?? 0) * DEGREES,
    wide,
    wide,
    tall * squash,
  ]);
  compose(on, held, 'XYZ');
  // where her chip is once she leans, then where it may be
  const middle: Place = [on[3] + on[2] * BODY, on[11] + on[10] * BODY, -(on[7] + on[6] * BODY)];
  const free = s.clear(middle, 0.168 * scale);
  const stands: Place = [
    wanted[0] + free[0] - middle[0],
    Math.max(wanted[1] + free[1] - middle[1], Math.min(wanted[1], 0)),
    wanted[2] + free[2] - middle[2],
  ];
  on[3] = stands[0];
  on[7] = -stands[2];
  on[11] = stands[1];
  s.put('chip', [0, BODY, 0], { on, own: true });
  const legs = pose.legs ?? 0;
  s.put('chip-legs', [0.14, BODY - 0.075, 0], { on, own: true, turn: [0, mix(0, -52, legs), 0] });
  s.put('chip-legs', [-0.14, BODY - 0.075, 0], {
    on,
    own: true,
    turn: [0, mix(0, 52, legs), 180],
  });
  const [across, up] = pose.look ?? [0, 0];
  const open = 1 - share(pose.lids ?? 0) * 0.9;
  for (const side of [-1, 1])
    s.put('chip-eye', [side * 0.074, BODY + 0.118, 0.08], {
      on,
      own: true,
      turn: [-up * 34, 0, across * 38],
      scale: [1, 1, open],
    });
  return stands;
}

type Leap = Pick<PucePose, 'at' | 'squash' | 'legs'>;
export interface Flight {
  readonly from: readonly [at: number, place: Place];
  readonly to: readonly [at: number, place: Place];
  readonly high: number;
}

/** From one place to another in one hop: she gathers herself, flies, and squashes on landing. */
export function leap(t: number, { from, to, high }: Flight): Leap {
  const [leaves, start] = from,
    [lands, end] = to;
  if (t <= leaves)
    return { at: start, squash: mix(1, 0.72, smooth(between(t, leaves - 0.14, leaves))), legs: 0 };
  if (t < lands) {
    const x = between(t, leaves, lands);
    return {
      at: arc(t, from, to, high),
      squash: 1 + 0.2 * Math.abs(Math.cos(x * Math.PI)),
      legs: Math.sin(x * Math.PI),
    };
  }
  const since = t - lands;
  return { at: end, squash: 1 - 0.34 * Math.exp(-since * 9) * Math.cos(since * 26), legs: 0 };
}

/** A run of hops from place to place, one every `each` seconds. */
export function hopping(
  t: number,
  begins: number,
  each: number,
  stops: readonly Place[],
  high = 0.26
): Leap {
  const last = stops.length - 2;
  // at the very instant a hop ends the next one has not begun: she is still landing, and only
  // the first hop gathers itself
  const i = Math.min(Math.max(Math.ceil((t - begins) / each - 1e-9) - 1, 0), last);
  const start = begins + i * each;
  return leap(t, { from: [start, stops[i]], to: [start + each * 0.82, stops[i + 1]], high });
}
