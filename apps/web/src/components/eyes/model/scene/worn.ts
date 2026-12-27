/**
 * What the weather makes a companion wear or hold: a scarf in the cold, a crown of frost in the
 * freezing cold, a fan in the heat. Each is carried by the part it belongs to, so it turns with
 * the head, leans with the body and is hidden by them where they stand before it. The scarf and
 * the crown were cut to its own body (`scripts/assets/companions/garments.py`).
 *
 * Nothing fades in: a garment grows out of the body that wears it, which hides it until it is
 * larger than the neck or the brow.
 */
import type { ChannelValues } from '../../rig/channels';
import { WEATHER_COLD_MAX } from '../../rig/ambient';
import { identity, type Matrix } from '../matrix';
import { carriedBy, type Vector } from '../theatre/space';
import type { Numbers } from '../theatre/numbers';
import { between, DEGREES, mix, pop, smooth, TURN, unit, visit, wrapped } from './curves';
import { place, tint, type DrawList } from './draws';
import type { Colour } from './particles';
import type { Places } from './places';

type Values = Readonly<ChannelValues>;

/** Where its garments are tied, as the file that holds them says it. */
export interface Garments {
  readonly knot: Vector;
  /** How its hanging ends lie: leaning forward (degrees), then how long they are. */
  readonly ends: Vector;
  /** The height of the band of frost. */
  readonly band: Vector;
}

const BREATH: Colour = [0.72, 0.83, 0.92];

/** A hanging end: where it leaves the knot, how it rests, and how late it follows. */
const TAILS = [
  { part: 'scarf-tail-long', at: [-0.02, -0.012, -0.045], rest: 0.1, follow: 1.5 },
  { part: 'scarf-tail-short', at: [0.055, 0.02, -0.03], rest: -0.42, follow: 1.15 },
] as const;

export function scarf(list: DrawList, neck: Readonly<Matrix>, { knot, ends }: Garments, v: Values) {
  const here = unit(v.weatherCold / WEATHER_COLD_MAX);
  const snug = mix(0.64, 1, pop(here, 0.08));
  place(list.add('scarf'), neck, [0, 0, 0], [snug, snug, 1]);
  const tied = pop(between(here, 0.35, 1));
  place(list.add('scarf-knot'), neck, knot, tied);
  // A positive trail carries the free ends to the viewer's right.
  const swing = Math.atan(v.scarfTrail);
  for (const { part, at, rest, follow } of TAILS)
    place(
      list.add(part),
      neck,
      [knot[0] + at[0], knot[1] + at[1], knot[2] + at[2]],
      tied * ends[1],
      [-ends[0] * DEGREES, rest - swing * follow, 0]
    );
}

const PUFFS = 3;

export function crown(list: DrawList, head: Readonly<Matrix>, { band }: Garments, v: Values) {
  const here = unit(v.weatherFreezing);
  const grown = pop(here, 0.1),
    snug = mix(0.86, 1, smooth(here));
  place(
    list.add('crown'),
    head,
    [0, -0.06 * (1 - snug), band[2] * (1 - grown)],
    [snug, snug, Math.max(grown, 0.02)]
  );
}

/** A breath leaves the mouth, widens and thins as it drifts away. */
export function breath(list: DrawList, head: Readonly<Matrix>, { mouth }: Places, v: Values) {
  const here = unit(v.weatherFreezing);
  for (let i = 0; i < PUFFS; i += 1) {
    const t = wrapped(v.ambientFall - i * 0.075) / 0.62;
    if (t >= 1) continue;
    const size = mix(0.12, 0.62 - i * 0.1, Math.sqrt(t));
    tint(
      place(
        list.add('card', 'clear'),
        head,
        [
          mouth[0] + mix(0, 0.5 - i * 0.14, t),
          mouth[1] - mix(0.03, 0.42, t) - i * 0.015,
          mouth[2] + mix(0, 0.16 + i * 0.07, t * t),
        ],
        [size, 1, size * 0.78]
      ),
      BREATH,
      here * 0.62 * visit(t, 0.12, 0.62)
    );
  }
}

/** The fan stands upright in the room whatever the turn of the hand that holds it. */
const ROOM: Readonly<Matrix> = identity();

/** How much the heat makes it raise its fan. */
const fanning = (v: Values) => smooth(unit(v.weatherHot / 0.85));
/** The arm that holds something up: out, forward so that it clears the cheek, elbow bent. */
export function holding(v: Values): Numbers {
  const held = fanning(v);
  return held > 0 ? { raiseL: 60 * held, forwardL: 50 * held, bendL: 40 * held } : NOTHING;
}
const NOTHING: Numbers = {};

export function fan(list: DrawList, hand: Readonly<Matrix>, places: Places, v: Values) {
  const [x, y, z] = places.palm ? carriedBy(hand, places.palm) : places.aside;
  // About once a second, then a rest: a wrist does not fan like a machine.
  const effort = smooth(0.5 + 0.9 * Math.sin(v.ambientDrift * TURN));
  const wave = Math.sin(v.ambientDrop * TURN) * effort;
  place(list.add('fan'), ROOM, [x - 0.05, y - 0.12, z + 0.04], pop(fanning(v)) * 1.02, [
    (9 + 9 * wave) * DEGREES,
    (-27 + 15 * wave) * DEGREES,
    -8 * DEGREES,
  ]);
}

export function sweat(
  list: DrawList,
  head: Readonly<Matrix>,
  places: Places,
  v: Values,
  moving: boolean
) {
  const here = unit(v.weatherHeat);
  for (const side of [1, -1] as const) {
    const t = moving ? wrapped(v.ambientFall + (side > 0 ? 0 : 0.46)) : 0.3;
    const gathered = smooth(between(t, 0, 0.22));
    const slid = between(t, 0.22, 0.8) ** 1.6;
    const size = 0.17 * here * gathered * (1 - between(t, 0.86, 1));
    if (size <= 0) continue;
    const [x, y, z] = places.temple(slid, side);
    place(
      list.add('drop', 'clear'),
      head,
      [x, y - size * 0.2, z],
      [size, size * 0.72, size * (1 + 0.25 * Math.sin(Math.PI * between(t, 0.22, 0.8)))]
    );
  }
}
