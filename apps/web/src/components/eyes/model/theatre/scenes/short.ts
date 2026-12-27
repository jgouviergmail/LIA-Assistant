/** The short ones: it arrives, it waves, a task is done. */
import { dust, confetti } from '../effects';
import { beating, bothSides, hop, together } from '../moves';
import type { Scene } from '../scene';

const STOPS = [-4.2, -2.9, -1.75, -0.75, 0] as const;
const LANDS = [0.36, 0.74, 1.1, 1.46] as const;
const n = (value: number) => value.toFixed(2);

/** It comes from the side in four hops, finds its balance, and waves. */
export const arrives: Scene = {
  length: 4.6,
  begins: 'entrance',
  room: { left: -5.2 },
  face: [
    [0, 'attentive'],
    [1.5, 'joy'],
    [3.6, 'tender'],
  ],
  body: together(
    ...LANDS.map((lands, i) =>
      hop(lands - 0.31, lands, 0.4 - i * 0.04, {
        x: [STOPS[i], STOPS[i + 1]],
        legs: 20,
        chained: i > 0,
      })
    ),
    bothSides(
      'raise',
      `0:30 ${LANDS.map(at => `${n(at - 0.15)}:70 ${at}:42 ${n(at + 0.09)}:20`).join(' ')}`
    ),
    {
      lean: '0:7 1.1:7 1.46:6 1.56:10o 1.78:-4 1.95:0 2.05:-8 3.5:-8 3.85:0',
      tilt: '0:-3 1.46:-3 1.6:7o 1.85:0 2.08:-12 3.5:-12 3.9:0',
      raiseL: '1.8:8 2.1:12 3.5:8 3.9:0',
      raiseR: '1.8:6 2.14:112s 3.45:112 3.85:0',
      bendR: `2.05:0 ${beating(2.16, 3.42, 0.18, 6, -44)} 3.7:0`,
      wristR: `2.05:0 ${beating(2.2, 3.46, 0.18, 24, -16)} 3.75:0`,
      glad: '1.6:0 1.8:1 3.3:1 3.6:0',
      gazeX: '0:0.7 1.4:0.5 1.6:0 4.6:0',
      gazeY: '0:0 4.6:0',
      yaw: '0:16 1.3:14 1.6:0',
      curve: '1.5:0 1.8:0.5 4.6:0.4',
    }
  ),
  things: s => LANDS.forEach((at, i) => dust(s.put, s.t - at, [STOPS[i + 1], 0, 0.1], 0.55, 6)),
};

/** It notices someone, gives a little jump, and waves. */
export const waves: Scene = {
  length: 2.9,
  face: [
    [0, 'attentive'],
    [0.35, 'joy'],
    [2.2, 'tender'],
  ],
  body: together(hop(0.22, 0.42, 0.12, { legs: 8 }), {
    lean: '0.4:0 0.62:-8 1.95:-8 2.3:0',
    tilt: '0.4:0 0.65:-12 1.95:-12 2.35:0',
    raiseR: '0.35:0 0.7:112s 1.95:112 2.35:0',
    raiseL: '0.15:0 0.32:24 0.6:8 2:6 2.35:0',
    bendR: `0.65:0 ${beating(0.75, 1.92, 0.17, 6, -44)} 2.15:0`,
    wristR: `0.65:0 ${beating(0.79, 1.96, 0.17, 24, -16)} 2.2:0`,
    glad: '0.4:0 0.55:1 1.9:1 2.15:0',
    gazeX: '0:0 2.9:0',
    gazeY: '0:0 2.9:0',
    curve: '0.3:0 0.55:0.5 2.9:0.3',
    brows: '0.1:0 0.25:0.04 0.8:0',
  }),
  // without hands, the whole body says it
  instead: {
    floating: { body: { lean: `0.4:0 ${beating(0.6, 1.95, 0.27, -11, 11)} 2.3:0` } },
    screen: { body: { tilt: `0.4:0 ${beating(0.6, 1.95, 0.27, -11, 11)} 2.3:0` } },
  },
  things: s => dust(s.put, s.t - 0.42, [0, 0, 0.1], 0.35, 6),
};

const STEPS = [0, 1, 2, 3, 4, 5] as const;
/** On every step of its dance, one value or the other. */
const steps = (late: number, odd: number, even: number) =>
  STEPS.map(i => `${(late + i * 0.29).toFixed(3)}:${i % 2 ? odd : even}`).join(' ');

/** A task is done: one great leap, all the way round, and a little victory dance. */
export const triumphs: Scene = {
  length: 4.6,
  seen: { left: 1.6, right: 1.6, above: 2 },
  room: { left: -3.2, right: 3.2, top: -3.2 },
  face: [
    [0, 'surprise'],
    [0.3, 'excited'],
    [0.75, 'joy'],
  ],
  body: together(
    hop(0.22, 0.86, 0.72, { legs: 32 }),
    ...STEPS.map(i => hop(1.02 + i * 0.29, 1.23 + i * 0.29, 0.1, { chained: i > 0 })),
    {
      spin: '0.22:0 0.86:360',
      lean: `0.98:0 ${steps(1.125, 10, -10)} 2.85:0`,
      tilt: `0.98:0 ${steps(1.15, 11, -11)} 2.9:0 3.2:6 4.2:0`,
      // the arm on the open side goes up, the other hangs
      raiseR: `0.1:0 0.2:-12 0.45:78 0.8:66 0.95:14 ${steps(1.125, 22, 114)} 2.9:30 3.4:10 3.7:0`,
      raiseL: `0.1:0 0.2:-12 0.45:78 0.8:66 0.95:14 ${steps(1.125, 114, 22)} 2.9:30 3.4:10 3.7:0`,
      glad: '0.6:0 0.75:1 3.1:1 3.4:0',
      curve: '0.3:0 0.8:0.6 4.6:0.4',
      glow: '0:1 0.3:1.6 3:1.2 4:1',
    }
  ),
  things: s => {
    confetti(s.put, s.t - 0.22);
    dust(s.put, s.t - 0.86, [0, 0, 0.1], 0.9);
  },
};
