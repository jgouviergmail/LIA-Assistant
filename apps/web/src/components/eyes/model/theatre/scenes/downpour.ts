/**
 * Nimbo's own: a heavy heart. A cloud that is sad rains, and shrinks as it does. Puce comes out
 * without knowing, opens her umbrella and waits under it; then the sun, and a rainbow.
 */
import { between, mix, scatter, smooth, unit as share } from '../../scene/curves';
import { together } from '../moves';
import { hopping, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

const UNDER: Place = [0.15, 0, 1.05],
  OUT: Place = [1.75, 0, 0.8];

function walker(t: number): PucePose | null {
  if (t <= 1 || t >= 9.9) return null;
  if (t < 2.3)
    return {
      own: true,
      ...hopping(t, 1, 0.4, [[3.2, 0, 1.05], [2.2, 0, 1.05], [1.15, 0, 1.05], UNDER], 0.26),
      yaw: -30,
    };
  if (t < 5) return { own: true, at: UNDER, look: [0, 0.9], lids: t < 2.7 ? 0 : 0.35 };
  if (t < 6.2)
    return {
      own: true,
      ...hopping(t, 5, 0.42, [UNDER, [0.95, 0, 0.95], OUT], 0.28),
      yaw: 25,
    };
  const cheers = Math.abs(Math.sin((t - 6.2) * 8)) * 0.14 * (1 - between(t, 8.6, 9.2));
  return { own: true, at: [OUT[0], cheers, OUT[2]], yaw: -25, look: [-0.5, 0.8] };
}

function umbrella(s: Stage, her: PucePose) {
  const open = smooth(between(s.t, 2.35, 2.6)) * (1 - smooth(between(s.t, 5, 5.3)));
  if (open <= 0.02) return;
  const [x, high, near] = her.at;
  s.put('umbrella-mast', [x + 0.05, high + 0.42, near], { own: true, scale: [1, 1, 0.4] });
  s.put('umbrella-canopy', [x + 0.05, high + 0.8, near], {
    own: true,
    scale: [0.46 * open, 0.46 * open, 0.5],
    turn: [10, 0, 0],
  });
}

function rain(s: Stage, falls: number) {
  if (falls <= 0) return;
  const wide = 2.1 * s.k('big');
  for (let i = 0; i < 26; i += 1) {
    const u = (s.t * 1.5 + scatter(i)) % 1,
      some = share(falls * 1.3 - scatter(i + 40) * 0.3);
    if (some < 0.1) continue;
    const x = (scatter(i + 7) - 0.5) * wide,
      near = 0.45 - scatter(i + 11) * 0.9;
    s.put('drop', [x, 0.62 * (1 - u * u), near], { own: true, clear: true, scale: 0.15 * some });
    if (u > 0.9)
      s.put('splash', [x, 0.02, near], {
        own: true,
        clear: true,
        scale: 0.12 * some,
        solid: (1 - u) * 8,
      });
  }
}

/** It drinks back what it wept. */
function drinks(s: Stage) {
  const way = between(s.t, 5.2, 6.4);
  if (way <= 0 || way >= 1) return;
  for (let i = 0; i < 12; i += 1) {
    const u = share(way * 1.8 - scatter(i) * 0.8);
    if (u > 0 && u < 1)
      s.put('drop', [(scatter(i + 5) - 0.5) * 2 * (1 - u), mix(0.03, 1.1, u * u), 0.5], {
        own: true,
        clear: true,
        scale: 0.13,
      });
  }
}

export const downpour: Scene = {
  length: 10.2,
  seen: { left: 1.8, right: 2.35, above: 2 },
  room: { right: 3.2, top: -3.2 },
  face: [
    [0, 'neutral'],
    [0.6, 'worried'],
    [1.4, 'sad'],
    [4.9, 'attentive'],
    [6, 'tender'],
    [7, 'joy'],
  ],
  body: together({
    big: '1.2:1 4.6:0.62 5.4:0.62 6.3:1.10 6.6:0.96 6.9:1.02 7.2:1',
    y: '1.2:0 4.6:0.12 5.4:0.10 6.4:0 7.0:0 7.2:0.14o 7.45:0i',
    sq: '0.5:1 0.8:0.9 1.2:1.08 1.5:1 6.9:1 7.1:0.88 7.25:1.12o 7.5:0.94 7.7:1',
    nod: '0.5:0 1.5:7 4.6:7 5.2:-3 7.0:0',
    lean: '1.6:0 2.2:-4 3.0:4 3.8:-3 4.6:0',
    lids: '1.5:0 1.8:0.25 4.4:0.3 4.9:0',
    gazeX: '0:0 2.2:0 2.6:0.6 3.4:0.6 4.0:0 4.8:0 5.1:0.8 5.9:0.7 6.5:0 10.2:0',
    gazeY: '0:0.2 1.4:0.7 2.6:0.9 3.4:0.9 4.0:0.5 4.8:0.2 5.1:-0.7 5.9:-0.7 6.5:0 10.2:0',
    curve: '1.4:0 1.7:-0.7 4.6:-0.5 5.2:0 7.0:0.6 10.2:0.5',
    glad: '7.0:0 7.15:1 9.3:1 9.6:0',
  }),
  story: {
    rain: '1.3:0 1.8:1 3.9:1 4.6:0',
    sun: '4.6:0 5.2:1b 8.9:1 9.4:0',
    arch: '6.4:0 7.1:1b 9.2:1 9.8:0',
  },
  things: s => {
    rain(s, s.k('rain'));
    drinks(s);
    const her = walker(s.t);
    if (her) {
      puce(s, her);
      umbrella(s, her);
    }
    const sun = s.k('sun');
    const sky: Place = [2.05, 2.75, -0.6];
    s.put('sun-core', sky, { own: true, scale: 0.95 * sun });
    s.put('sun-rays', sky, { own: true, scale: 0.95 * sun, turn: [0, s.t * 14, 0] });
    const arch = s.k('arch');
    // it opens from behind the cloud, its feet on the ground
    const wide = 1.1 * arch;
    s.put('rainbow', [0, 0.05, -0.9], { own: true, scale: [wide, 1.1, wide] });
  },
};
