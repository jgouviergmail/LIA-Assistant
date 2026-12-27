/**
 * The high five. It holds out its hand and waits for the person's (`offered`): a ring says where
 * to touch. If the hand comes, `met` takes over from there; if nobody comes, Puce does it.
 * A body without hands offers its forehead.
 */
import { between, smooth } from '../../scene/curves';
import { burst, dust, ownly, ripple } from '../effects';
import { beating, hop, together, type Moves } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Score, Stage } from '../scene';

/** Where the hand, or the forehead, is met. */
export function palmOf(s: Stage): Place {
  if (s.card.five === 'hand') {
    const [x, high, near] = s.hand('r').at;
    return [x + 0.08, high + 0.05, near + 0.35];
  }
  const [x, high, near] = s.fit([0, 1.95, 0.6]);
  return [x, high, near + 1.6];
}
/** How long the hand stays there for the person. */
export const OFFERED = { from: 0.7, to: 4.3 } as const;

const brows = (body: Moves): Readonly<Record<'sprite' | 'floating' | 'screen', Score>> => ({
  sprite: { body },
  floating: { body },
  screen: { body },
});

/** Nobody came: she goes to where the hand really is, whoever holds it out. */
function friend(s: Stage, mark: Place): PucePose | null {
  const { t } = s;
  if (t <= 5.2) return null;
  const waits: Place = [Math.max(1.95, mark[0] + 0.5), 0, 0.75];
  if (t < 6.35)
    return {
      ...hopping(t, 5.2, 0.4, [[3.5, 0, 0.75], [2.7, 0, 0.75], waits], 0.3),
      yaw: -30,
      look: [-0.5, 0.7],
    };
  if (t < 6.72)
    return {
      ...leap(t, { from: [6.4, waits], to: [6.72, mark], high: 0.35 }),
      yaw: -35,
      look: [-0.4, 0.2],
      lean: -24 * between(t, 6.5, 6.7),
    };
  return {
    ...leap(t, { from: [6.72, mark], to: [7.2, [waits[0] + 0.15, 0, 0.75]], high: 0.4 }),
    yaw: -25,
    look: [-0.5, 0.8],
  };
}

/** She goes to where the hand really is, whoever holds it out; once they met, the hand comes
 * down and the place does not. */
const meeting = (s: Stage): Place =>
  s.mark('meeting', 6.72, () => {
    if (s.card.five !== 'hand') return s.fit([0.35, 1.55, 1.55]);
    const [x, high, near] = s.hand('r').at;
    return [x + 0.16, high - 0.16, near + 0.3];
  });

export const offered: Scene = {
  length: 8.8,
  seen: { right: 2 },
  offers: s => (s.t > OFFERED.from && s.t < OFFERED.to ? palmOf(s) : null),
  face: [
    [0, 'joy'],
    [0.5, 'excited'],
    [3.1, 'attentive'],
    [3.9, 'question'],
    [4.7, 'sad'],
    [5.5, 'attentive'],
    [6.72, 'joy'],
  ],
  body: together(hop(0.14, 0.36, 0.11), hop(6.74, 7, 0.22, { legs: 14 }), {
    lean: '0.2:0 0.45:-8s 4.3:-8 4.9:-2 5.6:-2 6.1:-9 6.72:-9 6.8:-3o 7.1:0',
    tilt: '0.2:0 0.45:-12s 4.3:-12 4.9:-3 5.6:-3 6.1:-12 6.72:-12 7.0:5 7.6:6 8.4:0',
    raiseR: `0.2:0 0.48:116s ${beating(0.6, 4.2, 0.42, 116, 106)} 4.4:110 5.0:52 5.6:50 6.05:116s 6.70:116 6.76:88o 6.95:70 7.3:24 7.7:0`,
    raiseL: '6.74:0 6.9:60 7.3:20 7.7:0',
    press: '4.5:0 5.0:0.6 5.6:0.5 6.0:0',
    nod: '3.0:0 4.4:0 4.9:8 5.5:8 5.8:2 6.3:0',
    gazeX:
      '0:0 1.6:0 1.7:0.95 2.2:0.95 2.3:0 3.2:0 3.3:0.95 3.8:0.95 3.9:0 4.5:0 4.6:0.7 5.4:0.6 5.6:1 6.7:0.95 6.95:0 8.8:0',
    gazeY:
      '0:0 1.6:0 1.7:0.15 2.2:0.15 2.3:0 3.2:0 3.3:0.15 3.8:0.15 3.9:0 4.5:0 4.6:0.4 5.1:0.8 5.5:0.8 5.7:0.75 6.35:0.7 6.7:0.1 6.95:0 8.8:0',
    curve: '0:0.3 3.0:0.3 3.6:0 4.9:-0.25 5.7:0.1 6.75:0.6 8.8:0.4',
    brows: '0.5:0 0.7:0.04 3.1:0.02 3.9:0.0 4.9:0',
    glad: '6.74:0 6.85:1 8.0:1 8.2:0',
  }),
  instead: brows({
    z: '0.2:0 0.54:0.9s 4.5:0.9 5.3:0',
    bow: '0.2:0 0.5:14b 4.5:14 5.3:3 6.1:3 6.4:0',
  }),
  things: s => {
    const { t } = s;
    const mark = meeting(s),
      her = friend(s, mark);
    if (her) puce(s, { ...her, own: true });
    burst(ownly(s.put), t - 6.72, [mark[0] - 0.04, mark[1] + 0.22, mark[2]], 1.2, 10);
    dust(s.put, t - 7, [0, 0, 0.1], 0.4);
    if (t <= OFFERED.from || t >= OFFERED.to) return;
    // here it is: a ring says where to touch
    const [x, high, near] = palmOf(s);
    const shows = smooth(between(t, OFFERED.from, OFFERED.from + 0.3));
    ripple(s.put, ((t - OFFERED.from) / 0.9) % 1, [x, high, near + 0.15], 0.34 * shows, [90, 0, 0]);
  },
};

/** The person's hand really met its own: everything follows from there. */
export const met: Scene = {
  length: 2.6,
  begins: 'follows',
  face: [[0, 'joy']],
  body: together(
    hop(0.18, 0.66, 0.5, { legs: 26 }),
    hop(0.95, 1.13, 0.07),
    hop(1.2, 1.38, 0.05, { chained: true }),
    {
      lean: '0:-8 0.07:-15o 0.3:0',
      tilt: '0:-12 0.07:-13o 0.3:0 0.9:0 1.04:8 1.28:-8 1.5:0',
      raiseR: '0:116 0.11:78o 0.26:40 0.42:74 0.66:60 0.85:20 1.04:48 1.16:16 1.28:48 1.6:0',
      raiseL: '0:0 0.24:20 0.4:74 0.66:60 0.85:20 1.04:48 1.16:16 1.28:48 1.6:0',
      spin: '0.18:0 0.66:360',
      glad: '0.05:0 0.15:1 1.7:1 2.0:0',
      curve: '0:0.3',
      glow: '0:1 0.08:1.6o 0.8:1.1 1.5:1',
    }
  ),
  instead: brows({
    z: '0:0.9 0.08:1.5o 0.45:0',
    bow: '0:14 0.15:27 0.45:0',
  }),
  things: s => {
    burst(
      ownly(s.put),
      s.t,
      s.mark('palm', 0.03, () => palmOf(s)),
      1.4,
      12
    );
    dust(s.put, s.t - 0.66, [0, 0, 0.1], 0.9);
  },
};
