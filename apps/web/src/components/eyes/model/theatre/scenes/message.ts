/**
 * A message leaves the person's hand as a paper plane. It goes once around the companion, whose
 * head follows it all the way round, as only a robot's can; it climbs, dives, and is swallowed.
 */
import { between, mix, smooth } from '../../scene/curves';
import { burst, dust } from '../effects';
import { bothSides, hop, together } from '../moves';
import type { Place, Scene, Stage } from '../scene';

const ORBIT = { from: 0.62, to: 1.95 } as const;
const DIVES = 2.45,
  SWALLOWED = 2.92;
/** Where it starts its round, and where it leaves it: a little more than one turn. */
const FIRST = 0.95,
  LAST = FIRST - Math.PI * 2 - 0.55;
const around = (angle: number): Place => [
  Math.sin(angle) * 1.72,
  1.35 + 0.55 * between(angle, 0.6, 7),
  Math.cos(angle) * 1.5 + 0.1,
];

interface Flight {
  readonly at: Place;
  readonly bank: number;
  readonly scale: number;
  /** Its nose, when the way it goes does not say it. */
  readonly climb?: number;
}
function flight(s: Stage, t: number): Flight | null {
  if (t < ORBIT.from) {
    const u = between(t, 0.1, ORBIT.from),
      to = around(FIRST);
    return {
      at: [mix(3.2, to[0], u), mix(-0.2, to[1], smooth(u)), mix(1.6, to[2], u)],
      bank: 40,
      scale: 1.75,
    };
  }
  if (t < ORBIT.to)
    return {
      at: around(mix(FIRST, LAST, between(t, ORBIT.from, ORBIT.to))),
      bank: 52,
      scale: 1.75,
    };
  const left = around(LAST);
  if (t < DIVES) {
    const u = between(t, ORBIT.to, DIVES);
    return {
      at: [
        mix(left[0], -0.1, smooth(u)),
        mix(left[1], 3.05, u * (2 - u)),
        mix(left[2], 0.1, smooth(u)),
      ],
      bank: 40,
      scale: 1.7,
    };
  }
  if (t >= SWALLOWED) return null;
  // nose down, into the place it brings up to it
  const u = between(t, DIVES, SWALLOWED),
    slot = s.on('head', [0, s.card.marks.top - 0.05, 0.02]);
  return {
    at: [mix(-0.1, slot[0], u), mix(3.05, slot[1], u * u), mix(0.1, slot[2], u)],
    bank: mix(40, 78, u),
    scale: 1.7 * mix(1, 0.7, between(u, 0.75, 1)),
    climb: mix(60, -90, smooth(u * 2.2)),
  };
}

const DEG = 180 / Math.PI;
function plane(s: Stage) {
  const here = flight(s, s.t);
  if (!here) return;
  const next = flight(s, s.t + 0.02) ?? here;
  const dx = next.at[0] - here.at[0],
    dz = next.at[2] - here.at[2],
    flat = Math.hypot(dx, dz);
  const heading = flat > 0.0015 ? Math.atan2(-dz, dx) * DEG : 0;
  const climb = here.climb ?? Math.atan2(next.at[1] - here.at[1], flat) * DEG;
  s.put('paper-plane', here.at, {
    turn: [here.bank, -climb, heading * (1 - between(s.t, 2.3, 2.5))],
    scale: here.scale,
  });
}

const CATCHES = '2.4:0 2.6:-6 2.88:64 3.08:54 3.26:8 3.42:8 3.6:44 3.74:14 3.88:40 4.15:0';

export const message: Scene = {
  length: 5.4,
  seen: { left: 1.5, right: 1.5, above: 1.9 },
  room: { top: -2.9 },
  face: [
    [0, 'attentive'],
    [0.9, 'question'],
    [1.9, 'excited'],
    [2.95, 'surprise'],
    [3.25, 'joy'],
    [4, 'thinking'],
  ],
  body: together(
    hop(2.62, 3.1, 0.42, { legs: 22 }),
    hop(3.5, 3.66, 0.06),
    hop(3.73, 3.89, 0.05, { chained: true }),
    bothSides('raise', CATCHES),
    {
      yaw: '0:0 0.15:0 0.62:38c 0.95:-50c 1.3:-165c 1.6:-270c 1.9:-358c 2.1:-370c 2.35:-360c 5.4:-360',
      nod: '0.6:0 1.0:-3 2.1:-9 2.6:-10 2.88:4 2.98:9o 3.2:0',
      tilt: '0.2:0 0.6:5 1.2:0 2.1:-4 2.6:0 3.4:0 3.58:9 3.8:-9 4.05:0 4.4:-5 5.2:0',
      lean: '1.0:0 1.3:-3 1.7:3 2.0:0 3.45:0 3.58:5 3.8:-5 4.0:0',
      gazeX: '0:0.2 0.2:0.9 0.6:0.6 2.0:-0.2 2.3:0 5.4:0',
      gazeY: '0:0 0.2:0.3 0.6:-0.2 2.0:-0.8 2.4:-1 2.9:-0.9 3.05:0 4.1:0 4.3:-0.5 5.0:-0.3 5.4:0',
      glow: '2.9:1 3.0:1.9o 3.6:1.2 5:1',
      brows: '2.9:0 3.0:0.04 3.4:0',
      glad: '3.35:0 3.45:1 4.0:1 4.15:0',
    }
  ),
  // a neck of flesh stops at the shoulder: he turns round on his heels instead
  instead: {
    butler: {
      body: {
        yaw: '0:0 0.15:0 0.62:38c 0.95:-40c 1.25:-58 1.6:-58 1.75:20 1.95:0',
        spin: '0.85:0 1.2:-120 1.6:-250 1.95:-360 5.4:-360',
      },
    },
  },
  things: s => {
    plane(s);
    dust(s.put, s.t - 3.1, [0, 0, 0.1], 0.6, 6);
    burst(s.put, s.t - 2.93, [0, 2.75, 0.1], 0.9, 8);
  },
};
