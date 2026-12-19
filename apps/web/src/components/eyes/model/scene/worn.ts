/**
 * What the weather makes BIP wear or hold: a scarf in the cold, a crown of frost in the
 * freezing cold, a fan in the heat. Each is carried by the bone it belongs to, so it turns
 * with the head, leans with the body and is hidden by them where they stand before it.
 *
 * Nothing fades in: a garment grows out of the body that wears it, which hides it until it
 * is larger than the neck or the brow.
 */
import type { ChannelValues } from '../../rig/channels';
import { WEATHER_COLD_MAX } from '../../rig/ambient';
import { carried, identity, type Matrix } from '../matrix';
import { between, DEGREES, mix, pop, smooth, TURN, unit, visit, wrapped } from './curves';
import { place, tint, type DrawList } from './draws';
import type { Colour } from './particles';

type Values = Readonly<ChannelValues>;

const BREATH: Colour = [0.72, 0.83, 0.92];

/** The neck and the knot, as the wool was cut (`scripts/assets/bip3d/props.py`). */
const NECK = [0, -0.045, 0] as const;
const KNOT = [0.275, -0.54, 0.585] as const;

/** A hanging end: where it leaves the knot, how it rests, and how late it follows. */
const TAILS = [
  { part: 'scarf-tail-long', at: [-0.02, -0.012, -0.045], rest: 0.1, follow: 1.5 },
  { part: 'scarf-tail-short', at: [0.055, 0.02, -0.03], rest: -0.42, follow: 1.15 },
] as const;

export function scarf(list: DrawList, body: Readonly<Matrix>, v: Values) {
  const here = unit(v.weatherCold / WEATHER_COLD_MAX);
  const snug = mix(0.64, 1, pop(here, 0.08));
  place(list.add('scarf'), body, [NECK[0] * (1 - snug), NECK[1] * (1 - snug), 0], [snug, snug, 1]);
  const tied = pop(between(here, 0.35, 1));
  place(list.add('scarf-knot'), body, KNOT, tied);
  // A positive trail carries the free ends to the viewer's right.
  const swing = Math.atan(v.scarfTrail);
  for (const tail of TAILS)
    place(
      list.add(tail.part),
      body,
      [KNOT[0] + tail.at[0], KNOT[1] + tail.at[1], KNOT[2] + tail.at[2]],
      tied,
      [0, tail.rest - swing * tail.follow, 0]
    );
}

/** Height of the band of frost on the brow: its crystals grow from there. */
const BAND = 1.985;
/** The mouth, on the glass, in the frame of the head. */
const MOUTH = [0.02, -0.7, 1.0] as const;
const PUFFS = 3;

export function crown(list: DrawList, head: Readonly<Matrix>, v: Values, moving: boolean) {
  const here = unit(v.weatherFreezing);
  const grown = pop(here, 0.1),
    snug = mix(0.86, 1, smooth(here));
  place(
    list.add('crown'),
    head,
    [0, -0.06 * (1 - snug), BAND * (1 - grown)],
    [snug, snug, Math.max(grown, 0.02)]
  );
  if (!moving) return;
  // A breath leaves the mouth, widens and thins as it drifts away.
  for (let i = 0; i < PUFFS; i += 1) {
    const t = wrapped(v.ambientFall - i * 0.075) / 0.62;
    if (t >= 1) continue;
    const size = mix(0.12, 0.62 - i * 0.1, Math.sqrt(t));
    tint(
      place(
        list.add('card', 'clear'),
        head,
        [
          MOUTH[0] + mix(0, 0.5 - i * 0.14, t),
          MOUTH[1] - mix(0.02, 0.42, t) - i * 0.015,
          MOUTH[2] + mix(0, 0.16 + i * 0.07, t * t),
        ],
        [size, 1, size * 0.78]
      ),
      BREATH,
      here * 0.62 * visit(t, 0.12, 0.62)
    );
  }
}

/** The middle of the palm at rest, on the viewer's left. */
const PALM = [-0.772, -0.03, 0.29] as const;
/** The fan stands upright in the room whatever the turn of the hand that holds it. */
const ROOM: Readonly<Matrix> = identity();

/** How much the heat makes BIP raise its fan: read by the pose of the arm as well. */
export const fanning = (v: Values) => smooth(unit(v.weatherHot / 0.85));

export function fan(list: DrawList, hand: Readonly<Matrix>, v: Values) {
  const at = (row: number) => carried(hand, row, PALM[0], PALM[1], PALM[2]);
  // About once a second, then a rest: a wrist does not fan like a machine.
  const effort = smooth(0.5 + 0.9 * Math.sin(v.ambientDrift * TURN));
  const wave = Math.sin(v.ambientDrop * TURN) * effort;
  place(list.add('fan'), ROOM, [at(0) - 0.05, at(1) - 0.19, at(2) + 0.04], pop(fanning(v)) * 1.02, [
    (9 + 9 * wave) * DEGREES,
    (-27 + 15 * wave) * DEGREES,
    -8 * DEGREES,
  ]);
}

/** The way of a bead of sweat, measured on the head: from the temple down the frame of the
 * glass, then off it. */
const SLIDE = [
  [0.8, -0.525, 1.86],
  [0.845, -0.555, 1.71],
  [0.86, -0.598, 1.52],
  [0.86, -0.606, 1.35],
  [0.86, -0.604, 1.18],
] as const;

/** A point along a way, from 0 to 1. */
function along(way: readonly (readonly number[])[], t: number, axis: number): number {
  const x = unit(t) * (way.length - 1);
  const i = Math.min(Math.floor(x), way.length - 2);
  return mix(way[i][axis], way[i + 1][axis], x - i);
}

export function sweat(list: DrawList, head: Readonly<Matrix>, v: Values, moving: boolean) {
  const here = unit(v.weatherHeat);
  for (const side of [1, -1] as const) {
    const t = moving ? wrapped(v.ambientFall + (side > 0 ? 0 : 0.46)) : 0.3;
    const gathered = smooth(between(t, 0, 0.22));
    const slid = between(t, 0.22, 0.8) ** 1.6;
    const size = 0.17 * here * gathered * (1 - between(t, 0.86, 1));
    if (size <= 0) continue;
    place(
      list.add('drop', 'clear'),
      head,
      [side * along(SLIDE, slid, 0), along(SLIDE, slid, 1) - size * 0.2, along(SLIDE, slid, 2)],
      [size, size * 0.72, size * (1 + 0.25 * Math.sin(Math.PI * between(t, 0.22, 0.8)))]
    );
  }
}
