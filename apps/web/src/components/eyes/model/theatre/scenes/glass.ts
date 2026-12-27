/**
 * The window. It comes to see who is behind the screen, and finds the glass before it finds
 * anyone. Its arm is shorter than its nose, so when it breathes on the glass it is Puce who
 * draws what it wants to say.
 */
import { between, mix, smooth, unit as share, within } from '../../scene/curves';
import { dizzy, ripple } from '../effects';
import { bothSides, hop, rocking, together } from '../moves';
import { leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

/** Where the glass of the person's own screen stands, in front of it. */
const GLASS = 4.55;
const HEART = { x: 0.74, high: 0.8 } as const;
const DRAWN = { from: 5.65, to: 7 } as const;
const HER_SIZE = 0.62;

/** The way along the heart, from 0 to 1. */
function pen(t: number): readonly [x: number, high: number] {
  const a = share(t) * Math.PI * 2;
  const x = 16 * Math.sin(a) ** 3,
    z = 13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a);
  return [HEART.x + (x / 34) * 0.4, HEART.high + ((z + 2.5) / 34) * 0.4];
}

/** Where the breath settles on the glass, for whoever breathes on it. The pane is one flat
 * thing: what is drawn on it is placed from there, across and up, and this far behind it, so it
 * keeps its shape and its order whatever the shape of the body. */
const paneOf = (s: Stage): Place => s.fit([HEART.x, HEART.high, GLASS]);
const onPane = ([x, high, near]: Place, across: number, up: number, behind: number): Place => [
  x + across,
  high + up,
  near - behind,
];
/** She paints this far behind the glass, in front of the mist and of the line she leaves. */
const HER_SIDE = 0.12;

function painter(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 4.95 || t > 8.1) return null;
  const pane = paneOf(s);
  const at = (u: number): Place => {
    const [x, high] = pen(u);
    return onPane(pane, x - HEART.x, high - HEART.high - 0.12, HER_SIDE);
  };
  /** Under the window, where she comes from and goes back to. */
  const under = (x: number, high: number): Place => [
    s.fit([x, high, GLASS])[0],
    high,
    pane[2] - HER_SIDE,
  ];
  if (t < 5.6)
    return {
      own: true,
      ...leap(t, { from: [5.15, under(1.35, -0.75)], to: [5.55, at(0)], high: 0.45 }),
      yaw: -14,
      look: [-0.4, -0.5],
      scale: HER_SIZE,
    };
  if (t < 7.05) {
    const u = between(t, DRAWN.from, DRAWN.to);
    const here = at(u),
      next = at(u + 0.02);
    const across = next[0] - here[0],
      down = here[1] - next[1];
    return {
      own: true,
      at: here,
      lean: within(across * 600, 24),
      legs: 0.4 + 0.3 * Math.sin(t * 40),
      look: [within(across * 60, 1), within(down * 60, 1)],
      scale: HER_SIZE,
    };
  }
  return {
    own: true,
    ...leap(t, { from: [7.12, at(1)], to: [7.62, under(1.5, -0.9)], high: 0.35 }),
    yaw: 160 * between(t, 7.12, 7.6),
    scale: HER_SIZE,
  };
}

const MIST: readonly (readonly [x: number, high: number, wide: number])[] = [
  [0, 0.02, 1.02],
  [0, 0.02, 0.86],
  [-0.24, -0.02, 0.7],
  [0.26, 0.06, 0.7],
];
function breath(s: Stage) {
  const fog = s.k('fog');
  if (fog <= 0.01) return;
  const size = mix(0.5, 1, smooth(fog)),
    pane = paneOf(s);
  for (const [x, high, wide] of MIST)
    s.put('card', onPane(pane, x, high, 0.25), {
      own: true,
      scale: [wide * size, 1, wide * 0.92 * size],
      clear: true,
      solid: fog,
      colour: [0.8, 0.88, 1],
      beat: [x * 5 + 2, 1, 0],
    });
  const drawn = between(s.t, DRAWN.from, DRAWN.to);
  if (drawn > 0.005)
    s.put('heart-line', onPane(pane, 0, 0, 0.22), {
      own: true,
      scale: 0.4,
      clear: true,
      solid: 0.95 * fog,
      beat: [-0.02, drawn * 1.04, 0.02],
    });
}

/** When the forehead meets the glass, and how hard. */
const KNOCKS = [
  [2.72, 1],
  [3.74, 0.5],
  [4.08, 0.5],
] as const;

export const glass: Scene = {
  length: 10.8,
  seen: { left: 1.7, right: 1.7, above: 1.7 },
  // it comes nearer: what is near is seen larger
  room: { left: -2.9, right: 2.9, top: -2.7, bottom: 2.1 },
  face: [
    [0, 'neutral'],
    [0.35, 'attentive'],
    [1.55, 'question'],
    [2.75, 'surprise'],
    [3.6, 'thinking'],
    [4.35, 'focused'],
    [5.2, 'attentive'],
    [7, 'tender'],
    [7.6, 'joy'],
    [9.4, 'neutral'],
  ],
  body: together(
    ...[0, 1, 2].map(i =>
      hop(0.6 + i * 0.36, 0.9 + i * 0.36, 0.1, {
        z: [i * 1.18, (i + 1) * 1.18],
        legs: 10,
        chained: i > 0,
      })
    ),
    hop(7.65, 7.83, 0.07),
    hop(7.9, 8.08, 0.07, { chained: true }),
    ...[0, 1, 2].map(i =>
      hop(9.3 + i * 0.34, 9.58 + i * 0.34, 0.1, {
        z: [3.54 - i * 1.18, 3.54 - (i + 1) * 1.18],
        legs: 10,
        chained: i > 0,
      })
    ),
    bothSides('raise', '2.72:0 2.82:56o 3.2:20 3.6:0 7.5:0 7.7:52 7.9:20 8.05:52 8.4:0'),
    {
      gazeX:
        '0:-0.5 0.35:-0.5 0.5:0 1.75:0 1.95:-0.75 2.25:-0.75 2.4:0 3.45:0 3.6:0 4.3:0 4.5:0.45 5.1:0.5 5.3:0.8 5.6:0.55 5.9:0.8 6.3:0.55 6.6:0.35 7.0:0.5 7.2:0.75 7.5:0.6 7.65:0 10.8:0',
      gazeY:
        '0:-0.2 0.35:-0.2 0.5:0 1.75:0.1 2.4:0 3.6:0.2 4.5:0.55 5.1:0.6 5.3:0.5 5.7:0.2 6.2:0.65 6.5:0.5 7.0:0.2 7.3:0.5 7.65:0 10.8:0',
      yaw: `1.7:0 1.95:-14 2.25:-14 2.45:6 2.62:0 2.86:0 ${rocking(2.95, 3.61, 0.11, 11, -11)} 4.3:0 4.55:10 7.4:9 7.65:0`,
      // too close: the forehead finds the glass before it does
      bow: '0.5:0 0.8:5 1.7:3 1.95:5 2.36:4 2.54:-4 2.72:16i 2.75:16 2.94:-9o 3.2:-3 3.5:0 3.56:0 3.74:15i 3.77:15 3.93:3o 3.96:3 4.08:15i 4.11:15 4.27:2o 4.35:2 4.6:7 5.1:5 5.4:2 7.5:2 7.65:0',
      nod: '2.36:0 2.54:-4 2.72:6i 2.75:6 2.94:-8o 3.25:0 4.35:0 4.6:3 5.2:0',
      tilt: '1.2:0 1.7:8 2.3:8 2.5:0 4.3:0 4.6:-7 5.1:-6 5.4:5 6.4:7 7.3:6 7.65:-8 8.0:8 8.4:-4 9.1:0',
      lean: '7.5:0 7.65:-4 8.0:5 8.4:0',
      press: '2.72:0 2.78:0.9o 3.0:0',
      lids: '2.70:0 2.73:1l 2.84:1 2.92:0 3.72:0 3.75:0.7 3.84:0 4.06:0 4.09:0.7 4.18:0',
      pupils: '2.74:1 2.85:0.6o 3.5:0.7 3.7:1',
      wide: '4.35:1 4.5:0.36 5.15:0.36 5.3:1',
      glad: '7.6:0 7.75:1 9.0:1 9.2:0',
      brows: '3.6:0 3.7:0.03 4.3:0.02 4.5:0',
    }
  ),
  story: {
    stars: '2.8:0 2.95:1 3.4:1 3.7:0',
    fog: '4.5:0 5.1:1 8.5:1 9.0:0',
  },
  things: s => {
    const { front, marks } = s.card;
    const [x, high] = s.on('head', [0, marks.eyes + 0.42, front]);
    for (const [at, size] of KNOCKS)
      for (const lag of [0, 0.1])
        ripple(s.put, (s.t - at - lag) / 0.5, [x, high, GLASS - 0.04], 0.72 * size, [90, 0, 0]);
    dizzy(s.put, s.t, s.k('stars'), s.head);
    breath(s);
    const her = painter(s);
    if (her) puce(s, her);
  },
};
