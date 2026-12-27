/**
 * The itch, at the very top of the head. Neither arm is long enough, nor both, and it will not
 * fly either. There is one thing left: the side of its own world, where nothing stands until it
 * leans on it.
 */
import { smooth, between } from '../../scene/curves';
import { burst, dust, ownly, ripple } from '../effects';
import { beating, hop, run, together } from '../moves';
import type { Scene } from '../scene';

const RUBS = { from: 6.25, to: 8.35 } as const;

export const itch: Scene = {
  length: 11,
  face: [
    [0, 'neutral'],
    [0.45, 'question'],
    [1, 'focused'],
    [4.05, 'sad'],
    [5, 'thinking'],
    [5.3, 'attentive'],
    [6.2, 'tender'],
    [8.4, 'surprise'],
    [9.1, 'neutral'],
  ],
  body: together(
    hop(3.18, 3.42, 0.22, { legs: 12 }),
    hop(3.5, 3.78, 0.3, { legs: 14, chained: true }),
    run(5.35, [0, 0.3, 0.6], { each: 0.24, pause: 0.08, high: 0.1 }),
    run(8.95, [0.6, 0.3, 0], { each: 0.22, pause: 0.06, high: 0.12 }),
    {
      gazeX:
        '0:0.2 0.35:0 1.1:-0.45 1.95:-0.45 2.2:0.45 3.0:0.45 3.2:0 4.0:0 4.6:0 5.05:0.9 5.9:0.95 6.2:0.5 8.35:0.4 8.4:-0.2 8.85:-0.2 9.3:0 9.65:-0.8 10.4:-0.75 10.8:0',
      gazeY:
        '0:0 0.35:0 0.5:-1o 3.9:-1 4.15:0.7 4.6:0.5 4.9:-0.5 5.2:0 5.9:0 8.35:-0.2 8.4:0 9.3:0 9.65:-0.6 10.4:-0.6 10.8:0',
      // a shiver at the very top
      tilt: '0.4:0 0.48:5 0.56:-5 0.64:5 0.72:-4 0.80:3 0.88:0 0.95:0 1.15:13 1.9:13 2.15:-13 2.95:-13 3.15:0 4.2:0 4.5:-5 5.1:0 5.9:0 6.2:9 8.34:9 8.4:6o 8.9:6 9.1:0',
      lean: `0.95:0 1.15:8 1.9:8 2.15:-8 2.95:-8 3.1:0 5.9:0 6.18:15 ${beating(6.3, 8.3, 0.125, 10, 21)} 8.4:15o 8.88:15 9.0:0 10.0:0 10.2:3 10.45:-3 10.7:0`,
      press: `4.0:0 4.3:0.8 4.8:0.6 5.1:0 ${beating(6.3, 8.3, 0.125, 0, 1)} 8.4:0.2`,
      sink: '4.0:0 4.35:1 4.85:0.8 5.1:0 8.36:0 8.42:0 8.9:0',
      nod: '0.4:0 0.5:-8 1.0:-4 1.9:-4 3.1:-4 3.75:-6 4.05:9o 4.6:8 4.95:0 6.2:-5 8.34:-5 8.4:0',
      yaw: '5.0:0 5.2:14 5.9:8 6.2:0 8.34:0 8.4:-10o 8.9:-9 9.1:0 9.6:-8 10.4:-8 10.8:0',
      raiseL: `0.92:0 1.2:116s 1.86:116 2.08:0 3.05:0 ${beating(3.2, 3.8, 0.1, 42, 86)} 3.95:-6 4.8:-6 5.1:0 6.1:0 6.3:10 8.3:10 8.5:0`,
      raiseR: `1.94:0 2.22:116s 2.9:116 3.05:20 ${beating(3.2, 3.8, 0.1, 42, 86)} 3.95:-6 4.8:-6 5.1:0 5.9:0 8.8:0`,
      // the arm next to the wall slips behind it
      forwardR: '5.95:0 6.2:-34 8.45:-34 8.85:0',
      bendL: `1.15:0 ${beating(1.22, 1.86, 0.08, 8, -34)} 2.0:0`,
      bendR: `2.18:0 ${beating(2.25, 2.89, 0.08, 8, -34)} 3.0:0`,
      wristL: `1.15:0 ${beating(1.26, 1.9, 0.08, 26, -20)} 2.0:0`,
      wristR: `2.18:0 ${beating(2.29, 2.93, 0.08, 26, -20)} 3.05:0`,
      // the leg that answers on its own, as a dog's does
      outL: `6.85:0 ${beating(6.9, 8.3, 0.1, 2, 28)} 8.38:20 8.85:20 8.98:0`,
      glad: '6.15:0 6.35:1 8.3:1 8.36:0',
      curve: '3.95:0 4.1:-0.5 4.9:0 6.2:0 6.4:0.8 8.3:0.8 8.38:0 9.6:0 11:0',
      wide: '1.0:1 1.15:0.7 2.95:0.65 4.0:1 8.35:1 8.42:0.5 9.2:0.5 9.6:0.35 10.4:0.35 10.7:1',
      skew: '9.4:0 9.65:-0.5 10.4:-0.5 10.7:0',
      brows: '8.35:0 8.41:0.05o 9.0:0.04 9.2:0',
      pupils: '8.35:1 8.41:0.62o 9.0:0.7 9.3:1',
      stiff: '8.32:0 8.38:1 8.9:1 9.0:0',
    }
  ),
  things: s => {
    const { t, card } = s;
    dust(s.put, t - 3.78, [0, 0, 0.1], 0.6, 6);
    const leans = smooth(between(t, 6.15, 6.35)) * (1 - smooth(between(t, 8.4, 8.8)));
    if (leans < 0.02) return;
    // rings spread where the corner of its head meets the wall
    const [x, high, near] = s.on('head', [card.half * 0.84, card.marks.eyes + 0.42, 0]);
    for (let i = 0; i < 3; i += 1)
      ripple(s.put, (t * 1.9 + i / 3) % 1, [x + 0.07, high, near + 0.1], 0.62 * leans, [0, 90, 0]);
    if (t > RUBS.from && t < RUBS.to && Math.sin(t * 25) > 0.6)
      burst(ownly(s.put), t % 0.25, [x + 0.02, high + 0.1, near + 0.3], 0.22, 4);
  },
};
