/**
 * Poked once too often. It turns its back, fists on its hips, nose in the air; it looks over its
 * shoulder, quickly, then a little too long. And it forgives, with a flower.
 */
import { between, DEGREES, smooth } from '../../scene/curves';
import { dust, hearts, whistle } from '../effects';
import { bothSides, hop, rocking, together } from '../moves';
import type { Scene, Stage } from '../scene';

function flower(s: Stage, grown: number) {
  if (grown <= 0.01) return;
  const sway = Math.sin(s.t * 3);
  if (!s.card.arms) {
    // without hands it grows on the side of its head, where no bow can hide it
    s.put('flower', [0.74 + 0.12 * grown, 1.9 + 0.36 * grown, 0.1], {
      on: s.head,
      turn: [0, 26 + sway * 8, 0],
      scale: 1.4 * grown,
    });
    return;
  }
  // held by its stem, and leaning out so that the side of its head does not hide it
  const tilt = 38 + sway * 5,
    long = 0.42 * grown;
  s.held('flower', 'r', {
    up: long * Math.cos(tilt * DEGREES),
    out: long * Math.sin(tilt * DEGREES),
    near: 0.06,
    turn: [0, tilt, 0],
    scale: 1.4 * grown,
  });
}

export const sulk: Scene = {
  length: 8.8,
  seen: { right: 1.5 },
  face: [
    [0, 'anger'],
    [4.2, 'bored'],
    [4.75, 'attentive'],
    [5.35, 'tender'],
    [6.4, 'joy'],
    [7.8, 'tender'],
  ],
  body: together(
    hop(0.06, 0.28, 0.16, { legs: 10 }),
    hop(0.56, 0.9, 0.16, { legs: 8 }),
    hop(4.98, 5.28, 0.16, { legs: 8 }),
    bothSides('raise', '0.9:0 1.2:44s 4.8:44 4.98:0'),
    bothSides('bend', '0.9:0 1.2:-95s 4.8:-95 4.98:0'),
    {
      spin: '0.56:0 0.90:-172 4.98:-172 5.28:-360 8.8:-360',
      raiseR: '5.3:0 5.62:78s 8.1:76 8.5:0',
      bendR: '5.3:0 5.62:26 7.1:24 7.5:4 8.1:2 8.5:0',
      nod: '0:0 0.2:5 1.0:-9s 2.2:-9 2.45:-3 3.0:-3 3.15:-9s 3.9:-9 4.2:0 5.3:0',
      yaw: '1.2:0 2.2:0 2.45:-112 2.98:-112 3.14:0o 3.85:0 4.2:-118 4.9:-118 5.3:0',
      tilt: '2.2:0 2.45:-7 2.98:-7 3.14:0 3.85:0 4.2:-8 4.9:-8 5.2:0 5.4:0 5.65:-9 7.2:-8 7.6:6 8.3:5 8.7:0',
      lean: `1.4:0 ${rocking(1.5, 2.15, 0.13, 0, 3)} 2.2:0 3.3:0 ${rocking(3.35, 3.85, 0.13, 0, 3)} 3.95:0 5.4:0 5.65:-6 7.2:-5 7.6:0`,
      gazeX: '0:0 2.2:0 2.4:-0.95 3.0:-0.95 3.2:0 3.9:0 4.2:-0.95 4.9:-0.9 5.3:0 8.8:0',
      gazeY: '0:0 5.3:0 5.5:0.4 5.9:0.4 6.2:0 8.8:0',
      shake: '0.28:0 0.3:0.010 0.48:0',
      curve: '0:0 4.2:0 4.5:0.35 5.2:0.5 6.2:0.5 8.8:0.4',
      glad: '6.4:0 6.5:1 7.6:1 7.8:0',
      sink: '3.18:0 3.5:0.7 3.8:0',
    }
  ),
  story: { steamy: '0.1:0 0.25:0.75 0.6:0.5 0.8:0' },
  // a trunk as broad as Boulon's leaves no hip to put a fist on, nor does a tailcoat
  instead: {
    oscar: {
      body: {
        raiseR: '0.9:0 1.2:26s 4.8:26 4.98:0 5.3:0 5.62:78s 8.1:76 8.5:0',
        raiseL: '0.9:0 1.2:26s 4.8:26 4.98:0',
        bendR: '0.9:0 1.2:-20s 4.8:-20 4.98:0 5.3:0 5.62:26 7.1:24 7.5:4 8.1:2 8.5:0',
        bendL: '0.9:0 1.2:-20s 4.8:-20 4.98:0',
      },
    },
    boulon: {
      body: {
        raiseR: '0.9:0 1.2:24s 4.8:24 4.98:0 5.3:0 5.62:78s 8.1:76 8.5:0',
        raiseL: '0.9:0 1.2:24s 4.8:24 4.98:0',
        bendR: '0.9:0 1.2:-16s 4.8:-16 4.98:0 5.3:0 5.62:26 8.1:24 8.5:0',
        bendL: '0.9:0 1.2:-16s 4.8:-16 4.98:0',
      },
    },
  },
  things: s => {
    const { t } = s;
    whistle(s.put, t, s.k('steamy') * 0.7, s.head);
    dust(s.put, t - 0.28, [0, 0, 0.1], 0.6, 6);
    flower(s, smooth(between(t, 5.3, 5.6)) * (1 - between(t, 8.35, 8.6)));
    const loves = smooth(between(t, 6.3, 6.6)) * (1 - smooth(between(t, 7.7, 8.1)));
    hearts(s.put, t, 0.9 * loves);
  },
};
