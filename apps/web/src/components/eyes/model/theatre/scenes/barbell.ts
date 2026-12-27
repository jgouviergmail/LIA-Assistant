/**
 * The barbell. It falls from nowhere; the companion will lift it, of course. Its nose reaches it
 * long before its hands do, then it pushes, runs, and the world does not move. Puce passes by,
 * looks at it, looks at us, and carries it off on her head. It takes the credit.
 */
import { between, mix, scatter, smooth } from '../../scene/curves';
import { burst, dizzy, dust } from '../effects';
import { beating, hop, together } from '../moves';
import { hopping, puce, type PucePose } from '../puce';
import type { Place, Scene, Stage } from '../scene';

const BAR = { x: 0.82, high: 0.255, near: 0.42, scale: 1.04 } as const;
/** A broad body needs a little more room beside it. */
const barX = (s: Stage) => BAR.x + Math.max(s.card.half - 1.12, 0) * 1.5;

function porter(s: Stage): PucePose | null {
  const { t } = s;
  if (t < 6.75) return null;
  const x = barX(s),
    under: Place = [x, 0, BAR.near];
  if (t < 7.35)
    return {
      ...hopping(
        t,
        6.75,
        0.34,
        [
          [3.6, 0, 0.95],
          [2.5, 0, 0.95],
          [1.75, 0, 1],
        ],
        0.22
      ),
      yaw: -38,
      look: [-0.5, 0.2],
    };
  // at the bar, then at us
  if (t < 7.62) return { at: [1.75, 0, 1], yaw: -40, look: [-0.9, 0.3] };
  if (t < 7.95) return { at: [1.75, 0, 1], yaw: 8, look: [0.1, 0.1], lids: 0.35 };
  if (t < 8.35)
    return {
      ...hopping(
        t,
        7.95,
        0.36,
        [
          [1.75, 0, 1],
          [x + 0.1, 0, 0.62],
        ],
        0.12
      ),
      yaw: -20,
      look: [-0.4, 0.3],
    };
  if (t < 8.75) {
    const crouches = smooth(between(t, 8.42, 8.55)) * (1 - smooth(between(t, 8.58, 8.7)));
    return {
      at: [x, 0, mix(0.62, BAR.near, smooth(between(t, 8.35, 8.5)))],
      squash: mix(1, 0.7, crouches),
      look: [0, 0.6],
    };
  }
  return {
    ...hopping(
      t,
      8.95,
      0.3,
      [under, [1.45, 0, 0.5], [2.1, 0, 0.6], [2.8, 0, 0.7], [3.7, 0, 0.8], [4.6, 0, 0.8]],
      0.16
    ),
    yaw: 30,
    look: [0.2, 0],
    lids: 0.2,
  };
}

/** What its feet throw behind it, and its brow too. */
function effort(s: Stage, pushes: number) {
  const { t } = s;
  if (pushes > 0.05)
    for (let i = 0; i < 7; i += 1) {
      const u = (t * 2.4 + i / 7) % 1;
      s.put('puff', [-1 - u * 0.85, 0.06 + u * 0.22, 0.3 - i * 0.08], {
        scale: 0.13 * pushes * Math.sin(Math.PI * Math.min(u * 1.2 + 0.1, 1)),
        colour: [0.78, 0.83, 0.94],
      });
    }
  if (t <= 4.6 || t >= 6.6) return;
  for (let i = 0; i < 3; i += 1) {
    const u = between((t - 4.6) % 0.7, i * 0.12, 0.5 + i * 0.07);
    if (u > 0 && u < 1)
      s.put('drop', [-1.35 - u * 0.5, 1.75 + i * 0.08 + 0.45 * u - 0.9 * u * u, 0.4], {
        scale: 0.14 * (1 - u * 0.5),
        turn: [0, -50, 0],
        clear: true,
      });
  }
}

function bar(s: Stage, her: PucePose | null, pushes: number) {
  const { t } = s,
    high = BAR.high + s.k('bar');
  const stands = her ? puce(s, her) : null;
  if (!her || !stands || t <= 8.62)
    s.put(
      'barbell',
      [barX(s) + (scatter(Math.floor(t * 30)) - 0.5) * 0.008 * pushes, high, BAR.near],
      {
        own: true,
        scale: BAR.scale,
      }
    );
  // carried off on one small head
  else if (her.at[0] < 4.4)
    s.put('barbell', [stands[0], stands[1] + high, stands[2]], {
      own: true,
      turn: [0, Math.sin(t * 21) * 2.5, 0],
      scale: BAR.scale,
    });
}

/** On the spot, as fast as it can. */
const runs = (step: number) => ({
  pitchL: `4.1:0 ${beating(4.2, 5.95, 0.1, step, -step)} 6.05:0`,
  pitchR: `4.1:0 ${beating(4.2, 5.95, 0.1, -step, step)} 6.05:0`,
});

export const barbell: Scene = {
  length: 12.4,
  seen: { left: 1.8, right: 1.95 },
  face: [
    [0, 'neutral'],
    [0.38, 'surprise'],
    [1, 'attentive'],
    [1.5, 'wink'],
    [2.35, 'focused'],
    [3.05, 'surprise'],
    [3.95, 'anger'],
    [6.05, 'tired'],
    [7, 'attentive'],
    [8.6, 'surprise'],
    [10, 'neutral'],
    [10.55, 'bored'],
    [11.15, 'wink'],
  ],
  body: together(
    // it falls where it was about to be: it jumps aside
    hop(0.4, 0.68, 0.24, { x: [0, -0.62], legs: 20 }),
    hop(2.22, 2.46, 0.08, { legs: 6 }),
    hop(3.14, 3.4, 0.13, { x: [-0.62, -0.86] }),
    hop(3.88, 4.08, 0.07, { x: [-0.86, -0.66] }),
    hop(6.15, 6.35, 0.05),
    hop(10.75, 10.95, 0.06),
    {
      gazeX:
        '0:0.3 0.2:0.5 0.9:0.8 1.35:0.8 1.5:0 2.2:0 2.4:0.8 3.0:0.8 3.15:0.2 3.8:0 4.0:0.7 6.05:0.5 6.6:0 6.9:0.95 7.9:0.95 8.4:0.8 9.2:0.9 10.0:1 10.45:1 10.6:0 12.4:0',
      gazeY:
        '0:-0.4 0.15:-1o 0.38:0.4o 0.9:0.6 1.35:0.6 1.5:0 2.2:0 2.4:0.6 3.1:0.2 4.0:0.5 6.05:0.6 6.7:0.2 7.4:0.5 8.4:0.6 8.8:0.3 10.0:0.2 10.6:0 12.4:0',
      nod: '0.12:0 0.22:-9 0.40:7o 0.9:4 1.4:0 2.3:0 2.6:8 3.02:10 3.05:10 3.22:-10o 3.55:0 4.1:7 6.0:7 6.2:9 6.9:3 7.4:4 8.5:3 8.7:-5 9.2:0 10.4:0',
      yaw: '0.3:0 0.7:14 1.3:12 1.5:0 6.5:0 6.95:14 8.4:12 10.2:17 10.45:15 10.65:0',
      spin: '2.18:0 2.48:62 3.14:62 3.42:20 3.88:20 4.1:62 6.12:62 6.38:14 10.72:14 10.97:0',
      lean: '1.35:0 1.6:-7 2.1:-7 2.25:0 11.0:0 11.25:-8 12.0:-8 12.3:0',
      tilt: '1.35:0 1.6:-12 2.1:-12 2.25:0 6.4:0 7.4:-5 8.6:-5 10.3:0 10.6:5 10.9:0 11.05:0 11.25:-12 12.0:-12 12.3:0',
      // the nose reaches it long before the hands do
      bow: `2.46:0 2.8:16 2.9:16 3.02:26i 3.05:26 3.24:-7o 3.55:0 4.08:0 4.3:24 ${beating(4.4, 5.9, 0.12, 23, 26)} 6.0:22 6.2:8 6.6:10 7.2:3 8.6:0`,
      forwardL: `2.4:0 2.65:66 ${beating(2.7, 2.97, 0.09, 56, 84)} 3.2:0 4.1:0 4.3:-32 6.0:-32 6.2:0`,
      forwardR: `2.4:0 2.65:66 ${beating(2.7, 2.97, 0.09, 84, 56)} 3.2:0 4.1:0 4.3:-32 6.0:-32 6.2:0`,
      // it runs, and the world does not move
      ...runs(34),
      shake: '4.3:0 4.8:0.006 5.8:0.012 6.0:0',
      raiseR:
        '0.40:0 0.56:62 0.76:8 0.9:0 1.34:0 1.62:112s 2.08:112 2.26:0 3.04:0 3.22:54 3.44:14 3.74:0 11.0:0 11.3:112s 12.0:112 12.35:0',
      bendR:
        '1.4:0 1.62:20 1.78:-30 1.94:20 2.1:-20 2.24:0 11.15:0 11.32:22 11.48:-30 11.64:22 12.0:20 12.3:0',
      raiseL: '0.40:0 0.56:62 0.76:8 0.9:0 3.04:0 3.22:54 3.44:14 3.74:0 10.3:0 10.55:34 10.8:0',
      press: '6.0:0 6.25:0.8 6.8:0.7 7.4:0',
      sink: `6.0:0 ${beating(6.2, 7.2, 0.17, 0.9, 0.25)} 7.5:0`,
      lids: '3.01:0 3.04:1l 3.16:1 3.26:0 6.1:0 6.3:0.5 6.9:0.4 7.1:0 10.6:0 10.75:1 10.86:1 11.0:0',
      curve:
        '2.35:0 2.6:-0.3 3.0:-0.3 3.2:0 4.1:0 4.4:-0.7 6.0:-0.8 6.9:-0.2 7.4:0 10.0:0 11.1:0 11.3:0.6 12.4:0.4',
      wide: '8.6:1 8.75:0.4 9.8:0.4 10.1:0.7 11.0:0.75 11.2:1',
      pupils: '4.1:1 5.8:0.7 6.1:1 8.6:1 8.7:0.6o 9.7:0.8 10.4:1',
      glow: '4.1:1 5.8:1.35 6.1:1',
    }
  ),
  // little feet under a round belly take shorter steps
  instead: { sprite: { body: runs(24) } },
  story: {
    bar: '0:3.4 0.36:0i 0.44:0.06o 0.52:0q 8.5:0 8.62:0.02 8.75:0.40b 12:0.40',
    ting: '11.4:0 11.5:1 11.9:0',
    stars: '3.05:0 3.15:1 3.6:1 3.85:0',
  },
  things: s => {
    const { t } = s;
    const pushes = smooth(between(t, 4.2, 4.5)) * (1 - smooth(between(t, 5.8, 6)));
    bar(s, porter(s), pushes);
    dust(s.put, t - 0.36, [barX(s), 0, 0.5], 1.15, 10);
    dust(s.put, t - 0.68, [-0.62, 0, 0.1], 0.6, 6);
    // the nose, on iron
    burst(s.put, t - 3.02, [0.03, 0.62, 0.95], 0.95, 9);
    dizzy(s.put, t, s.k('stars') * 0.9, s.head);
    effort(s, pushes);
    // and it will take the credit for it
    const ting = s.k('ting');
    if (ting <= 0.02) return;
    const [x, high] = s.hand('r').at;
    s.put('star', [x + 0.1, high + 0.2, 0.5], {
      own: true,
      scale: 1.3 * ting,
      turn: [0, t * 160, 0],
    });
  },
};
