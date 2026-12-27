/** The two things several weathers share: a cloud that floats and a drop that falls. */
import type { Matrix } from '../matrix';
import { between, mix, pop, smooth, TURN } from './curves';
import { place, tint, type DrawList, type PropDraw } from './draws';

/** A colour as light, from 0 to 1. */
export type Colour = readonly [number, number, number];
export const WHITE: Colour = [1, 1, 1];

/** A cloud arrives from the side with its weather and floats on the slow drift. */
export function cloud(
  list: DrawList,
  sky: Readonly<Matrix>,
  arrived: number,
  drift: number,
  at: readonly [number, number, number],
  scale: number,
  colour: Colour
): PropDraw {
  const sway = Math.sin(drift * TURN);
  return tint(
    place(
      list.add('cloud'),
      sky,
      [at[0] - 0.4 * (1 - smooth(arrived)) + 0.05 * sway, at[1], at[2] + 0.03 * sway],
      scale * pop(arrived),
      [0, 0, 0.06 * sway]
    ),
    colour
  );
}

/** One drop: it lets go, falls faster and faster, and flattens into a ring. `t` goes from 0 to
 * 1, over one place, from one height to another. */
export function raindrop(
  list: DrawList,
  sky: Readonly<Matrix>,
  t: number,
  [x, y]: readonly [number, number],
  [from, to]: readonly [number, number],
  size: number
) {
  const falling = between(t, 0, 0.8);
  if (falling < 1) {
    place(
      list.add('drop', 'clear'),
      sky,
      [x, y, mix(from, to, falling * falling) + size * 0.5],
      [size * 0.8, size * 0.8, size * (0.85 + 0.75 * falling)]
    );
    return;
  }
  const spread = between(t, 0.8, 1);
  const ring = size * (0.25 + 1.1 * spread);
  tint(
    place(list.add('splash', 'clear'), sky, [x, y, to + 0.012], [ring, ring, size * 0.5]),
    WHITE,
    1 - spread
  );
}
