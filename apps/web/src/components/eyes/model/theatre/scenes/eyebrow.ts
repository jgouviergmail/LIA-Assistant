/**
 * The stolen eyebrow. Puce climbs on its face, tugs three times, and leaves with a brow she
 * wears better than it did. She throws it back; it lands crooked; she has the last kick.
 */
import { between, mix, smooth } from '../../scene/curves';
import { burst } from '../effects';
import { bothSides, hop, together } from '../moves';
import { hopping, leap, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';
import { arc } from '../tracks';

/** The brow on the viewer's right, on BIP's face. */
const BROW: Place = [0.307, 1.605, 0.735];
const HERS: Place = [1.42, 0, 0.5],
  PERCH: Place = [0.33, 1.6, 0.8],
  KICK: Place = [1.02, 1.62, 0.55],
  AFTER: Place = [1.75, 0, 0.5];

function arrives(s: Stage): PucePose {
  const { t } = s;
  if (t < 1.75)
    return {
      ...hopping(t, 0.35, 0.42, [[2.75, 0, 0.5], [2.1, 0, 0.5], HERS], 0.3),
      yaw: t < 1.15 ? -42 : -24,
      look: t < 1.15 ? [0, 0] : [-0.6, 0.9],
    };
  if (t < 2.2)
    return {
      ...leap(t, { from: [1.75, HERS], to: [2.12, PERCH], high: 0.55 }),
      yaw: -18,
      look: [-0.5, 0.3],
      lean: -14 * between(t, 1.75, 1.95) * (1 - between(t, 2, 2.12)),
    };
  // three tugs, each one higher
  const tug = s.k('tug');
  return {
    at: [0.33, 1.585 + tug, 0.8],
    squash: 1 + tug * 1.5,
    look: [0, -0.9],
    lids: 0.25,
    lean: Math.sin(t * 30) * 2.5 * between(t, 2.5, 2.7),
  };
}

/** She wears it, strikes two poses, and laughs. */
function struts(s: Stage): PucePose {
  const { t } = s,
    pose = s.k('pose');
  const laugh = between(t, 5.75, 5.9) * (1 - between(t, 6.75, 6.95));
  let look: readonly [number, number] = [pose * 0.5, 0.2];
  if (t < 4.35) look = [0, -0.9];
  else if (laugh > 0.1) look = [-0.5, 0.4];
  return {
    at: [HERS[0], Math.abs(Math.sin(t * 13)) * 0.1 * laugh, HERS[2]],
    yaw: -12 + pose * 10,
    lean: pose * 15,
    squash: s.k('prance', 1),
    look,
    lids: Math.max(s.k('languid'), laugh * 0.9),
  };
}

function givesItBack(t: number): PucePose {
  if (t < 7.6)
    return {
      at: HERS,
      squash: mix(1, 0.75, smooth(between(t, 7.05, 7.18)) * (1 - between(t, 7.18, 7.24))),
      lean: mix(12, -12, smooth(between(t, 7.12, 7.26))),
      yaw: -22,
      look: [-0.8, 0.8],
    };
  const tells = t >= 8.35 && t < 8.75;
  if (t < 9.25)
    return {
      at: HERS,
      yaw: t < 8.35 ? -25 : 0,
      look: tells ? [0, 0] : [-0.8, 0.8],
      lids: between(t, 8.35, 8.5) * (1 - between(t, 8.85, 8.95)) * 0.62,
    };
  if (t < 9.58)
    return {
      ...leap(t, { from: [9.22, HERS], to: [9.56, KICK], high: 0.34 }),
      yaw: -50,
      lean: -30 * between(t, 9.3, 9.5),
    };
  if (t < 9.95)
    return {
      ...leap(t, { from: [9.58, KICK], to: [9.95, AFTER], high: 0.28 }),
      yaw: mix(-50, 60, between(t, 9.58, 9.9)),
    };
  return { ...hopping(t, 10, 0.3, [AFTER, [2.45, 0, 0.5], [3.2, 0, 0.5]], 0.28), yaw: 58 };
}

function thief(s: Stage): PucePose {
  const { t } = s;
  if (t < 3.16) return arrives(s);
  if (t < 3.85)
    return {
      ...leap(t, { from: [3.16, [0.33, 1.72, 0.8]], to: [3.78, HERS], high: 0.42 }),
      yaw: mix(0, 340, between(t, 3.16, 3.72)),
    };
  return t < 7.05 ? struts(s) : givesItBack(t);
}

/** The brow is light on a glass, ink on a skin: the prop is seen in that colour. */
function stolen(s: Stage, her: PucePose) {
  const { t } = s;
  if (t < 3.12 || t > 7.56) return;
  const [x, high, near] = s.fit(her.at),
    size = s.card.face,
    lean = her.lean ?? 0;
  const brow = (at: Place, turn: readonly [number, number, number], scale: number | Triple) =>
    s.put('brow', at, { own: true, turn, scale, colour: s.card.browInk });
  // carried off above her head
  if (t < 4.28)
    brow([x, high + 0.5, near + 0.02], [0, Math.sin(t * 16) * 9, her.yaw ?? 0], 0.96 * size);
  else if (t < 7.16) {
    const on = between(t, 4.28, 4.5);
    brow(
      [
        x + lean * 0.0019 + 0.002 * (her.yaw ?? 0),
        mix(high + 0.5, high + 0.205 * (her.squash ?? 1), smooth(on)),
        mix(near + 0.02, near + 0.205, on),
      ],
      [0, lean, 0],
      [mix(0.96 * size, 0.84, on), 1.2, mix(0.96 * size, 1.5, on)]
    );
  } else
    brow(
      arc(t, [7.18, [x, 0.5, near + 0.05]], [7.56, s.fit(BROW)], 0.42),
      [0, mix(0, -330, between(t, 7.18, 7.56)), 0],
      0.97 * size
    );
}
type Triple = readonly [number, number, number];

export const eyebrow: Scene = {
  length: 11.2,
  seen: { right: 1.9 },
  face: [
    [0, 'bored'],
    [1.2, 'attentive'],
    [2.2, 'question'],
    [3.12, 'surprise'],
    [4.25, 'neutral'],
    [4.75, 'anger'],
    [5.72, 'joy'],
    [7.2, 'attentive'],
    [7.62, 'neutral'],
    [7.95, 'tender'],
    [9.56, 'surprise'],
    [10.2, 'attentive'],
  ],
  body: together(
    // each tug lifts it a little; the last one lets it drop
    {
      y: '2.35:0 2.45:0.03o 2.58:0i 2.7:0.05o 2.82:0i 3.0:0.10o 3.12:0.11 3.24:0q',
      press: '3.24:0 3.3:0.9o 3.55:0',
      sink: '2.05:0 2.14:1o 2.35:0 3.25:0 3.34:1o 3.6:0',
    },
    hop(5.72, 5.9, 0.06),
    hop(5.96, 6.14, 0.06, { chained: true }),
    hop(6.2, 6.38, 0.05, { chained: true }),
    hop(6.44, 6.6, 0.04, { chained: true }),
    bothSides('raise', '5.6:0 5.8:22 6.6:22 6.85:0'),
    {
      gazeX:
        '0:-0.6 0.8:-0.6 1.0:0.95o 1.7:0.95 2.05:0.55 2.5:0.45 3.1:0.5 3.2:0 3.5:0.3 3.8:0.95 7.15:0.95 7.5:0.45 7.65:0 8.9:0 9.2:0.9 9.5:0.8 9.6:0 10.0:0.2 10.2:1 11.2:0.7',
      gazeY:
        '0:-0.3 0.8:-0.35 1.0:0.55o 1.7:0.5 2.0:-0.5 2.1:-0.95 3.1:-1 3.25:0 3.8:0.55 7.15:0.5 7.35:-0.5 7.6:0 9.1:0 9.3:0.2 9.6:-0.3 10.2:0.5 11.2:0.2',
      yaw: '0:-9 0.8:-9 1.05:17 1.8:14 2.05:3 3.1:0 3.16:-14o 3.7:8 4.1:19 5.7:17 6.8:15 7.45:8 7.58:-16o 7.9:0 9.1:0 9.3:10 9.54:8 9.6:-12o 10.0:0 10.3:17 11.2:8',
      nod: '1.9:0 2.1:7o 2.4:-4 3.08:-9 3.16:-10o 3.6:0 4.2:5 5.6:7 5.75:-8 6.0:4 6.2:-6 6.4:4 6.6:-5 6.9:0',
      tilt: '0:-4 1.0:3 2.05:4 2.5:-2 3.05:-7 3.2:8o 3.7:0 4.8:10 5.6:12 5.8:-4 6.1:5 6.4:-4 6.7:3 7.0:0 7.54:0 7.6:-12o 8.0:-2 8.6:5 9.5:5 9.6:-10o 10:0',
      lean: '3.1:0 3.25:-11o 3.7:0 4.6:0 5.0:6 5.65:8 5.8:-2 7.0:0',
      glad: '5.72:0 5.85:1 6.75:1 6.95:0',
      baldR: '3.12:0 3.13:1h 7.55:1 7.56:0h',
      crookR: '7.55:0 7.56:0.36h 9.55:0.36 9.66:-0.12o 9.8:0.04 9.9:0',
      crookHighR: '7.55:0 7.56:0.045h 9.55:0.045 9.62:0.05o 9.8:0',
      browL:
        '2.15:0 2.4:0.035 3.1:0.05 3.8:0.0 4.7:0 4.8:-0.02 5.6:-0.03 5.75:0.03 6.8:0 8.5:0 8.7:0.03 9.5:0.03 9.9:0',
      frownL: '4.7:0 4.9:10 5.5:14 5.65:0',
      wide: '4.75:1 4.9:0.6 5.55:0.55 5.62:1.3 6.9:1',
      curve: '4.75:0 4.9:-0.25 5.4:-0.2 5.6:0.6 5.8:0.6 7:0 7.65:0 8:0.4 9.5:0.4',
      skew: '5.3:0 5.55:0.5 5.65:0',
      raiseL: '2.0:0 2.2:14 3.1:20 3.22:52o 3.6:0',
      raiseR: '2.0:0 2.2:14 3.1:20 3.22:58o 3.6:0',
    }
  ),
  story: {
    tug: '2.35:0 2.45:0.055o 2.58:0.01 2.7:0.085o 2.82:0.02 3.0:0.16o 3.12:0.17',
    pose: '4.35:0 4.55:-1b 4.95:-1 5.15:1b 5.55:1 5.75:0',
    prance: '4.3:1 4.42:0.8 4.56:1.08o 4.8:1 5.05:1 5.1:0.86 5.2:1.06o 5.4:1',
    languid: '4.5:0 4.6:0.45 5.6:0.45 5.75:0',
  },
  things: s => {
    const her = thief(s);
    puce(s, her);
    burst(s.put, s.t - 3.12, [BROW[0] + 0.05, BROW[1] + 0.1, 0.82], 0.8);
    burst(s.put, s.t - 7.56, [BROW[0], BROW[1], 0.82], 0.6, 6);
    burst(s.put, s.t - 9.56, [0.62, 1.62, 0.75], 0.65, 6);
    stolen(s, her);
  },
};
