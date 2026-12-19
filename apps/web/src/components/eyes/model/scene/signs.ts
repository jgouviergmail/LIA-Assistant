/**
 * The signs that say a feeling aloud: the marks that float above the head, a tear, a bead of
 * sweat, a spark; and the two things a weather scene brings to BIP, the first drop of a rain
 * and the first flake of a snow.
 *
 * A mark and a tear happen once, so they are told their age in milliseconds by the clock
 * that steps the rig; the drop and the flake travel on a path the scene itself drives.
 */
import type { ChannelValues } from '../../rig/channels';
import type { EyeAccessory } from '../../expression-engine';
import type { Matrix } from '../matrix';
import { between, DEGREES, mix, pop, smooth, TURN, unit } from './curves';
import { place, tint, type DrawList, type PropName } from './draws';
import { raindrop, WHITE } from './particles';

/** What floats above the head, by the glyph the expression engine names. */
const MARKS: Readonly<Record<string, PropName>> = {
  '?': 'mark-question',
  '!': 'mark-exclamation',
  z: 'mark-sleep',
  '…': 'mark-dot',
};
export const hasMark = (glyph: string) => glyph in MARKS;

export interface MarkMoment {
  readonly glyph: string;
  /** Since it appeared, then since it began to leave (null while it stays). */
  readonly age: number;
  readonly leaving: number | null;
}

/** How long a mark takes to arrive and to go, in milliseconds. */
export const MARK_IN_MS = 460;
export const MARK_OUT_MS = 250;

/** Where a mark floats, in the frame of the head. */
export type Perch = readonly [x: number, y: number, z: number];

/** The dots of a thought hop one after the other; the letters of a snore climb away. */
function thought(list: DrawList, head: Readonly<Matrix>, size: number, age: number, at: Perch) {
  for (let i = 0; i < 3; i += 1) {
    const beat = (age / 1400 - i * 0.16) % 1;
    const hop = Math.max(0, Math.sin(Math.max(beat, 0) * TURN));
    place(
      list.add('mark-dot'),
      head,
      [at[0] + (i - 1) * 0.23 * size, at[1], at[2] + 0.15 + 0.1 * hop],
      size * (0.95 + 0.16 * hop)
    );
  }
}

function snore(list: DrawList, head: Readonly<Matrix>, size: number, age: number, at: Perch) {
  for (let i = 0; i < 3; i += 1) {
    const t = (age / 3600 + i / 3) % 1;
    const solid = Math.min(unit(t / 0.14), unit((1 - t) / 0.3));
    if (solid <= 0) continue;
    place(
      list.add('mark-sleep'),
      head,
      [at[0] + 0.12 + 0.5 * t + 0.05 * Math.sin(t * 9), at[1], at[2] + 0.09 + 0.62 * t],
      size * mix(0.5, 1.15, t) * solid,
      [0, (-10 + 22 * Math.sin(t * 7)) * DEGREES, 0]
    );
  }
}

export function mark(list: DrawList, head: Readonly<Matrix>, moment: MarkMoment, at: Perch) {
  const part = MARKS[moment.glyph];
  if (!part) return;
  const size =
    pop(moment.age / MARK_IN_MS, 0.22) *
    (moment.leaving === null ? 1 : 1 - smooth(moment.leaving / MARK_OUT_MS));
  if (size <= 0) return;
  if (part === 'mark-dot') return thought(list, head, size, moment.age, at);
  if (part === 'mark-sleep') return snore(list, head, size, moment.age, at);
  const sway = Math.sin((moment.age / 2600) * TURN);
  place(
    list.add(part),
    head,
    [at[0], at[1], at[2] + 0.025 * Math.sin((moment.age / 1900) * TURN)],
    size * 0.98,
    [0, sway * 5 * DEGREES, sway * 16 * DEGREES]
  );
}

export interface AccessoryMoment {
  readonly kind: EyeAccessory;
  /** How much of its life is over, from 0 to 1. */
  readonly share: number;
}

/** A tear swells at the outer corner of BIP's right eye, hangs a beat, then runs down. */
function tear(list: DrawList, head: Readonly<Matrix>, t: number) {
  const swollen = pop(t / 0.2, 0.1);
  const run = between(t, 0.42, 1) ** 1.7;
  const size = 0.2 * swollen * (1 - between(t, 0.9, 1));
  place(
    list.add('drop', 'clear'),
    head,
    [-0.53 - 0.02 * run, -0.665 + 0.03 * run, mix(1.25, 0.86, run)],
    [size, size * 0.7, size * (1 + 0.3 * Math.sin(Math.PI * run))]
  );
}

/** A bead of sweat pops at the temple, quivers and flicks away. */
function bead(list: DrawList, head: Readonly<Matrix>, t: number) {
  const away = between(t, 0.58, 1);
  const size = 0.2 * pop(t / 0.24, 0.2) * (1 - 0.35 * away) * (1 - between(t, 0.86, 1));
  const quiver = 0.02 * Math.sin(t * 46) * (1 - away) * between(t, 0.2, 0.4);
  place(
    list.add('drop', 'clear'),
    head,
    [0.83 + quiver + 0.42 * away, -0.56 - 0.1 * away, 1.84 + 0.5 * away - 0.25 * away * away],
    size,
    [0, (-24 - 30 * away) * DEGREES, 0]
  );
}

/** A spark of delight turns as it opens, and goes. */
function spark(list: DrawList, head: Readonly<Matrix>, t: number) {
  const size = pop(t / 0.35, 0.25) * (1 - smooth(between(t, 0.62, 1)));
  const star = (x: number, z: number, scale: number, late: number) =>
    place(
      list.add('star'),
      head,
      [x, -0.62, z],
      scale * (late ? pop(between(t, late, late + 0.35), 0.2) * (1 - between(t, 0.7, 1)) : size),
      [0, mix(-40, 28, smooth(t)) * DEGREES, mix(-30, 30, t) * DEGREES]
    );
  star(0.86, 2.05, 1.05, 0);
  star(1.1, 1.82, 0.55, 0.2);
  star(0.66, 2.24, 0.42, 0.34);
}

const ACCESSORIES = { tear, sweat: bead, sparkle: spark } as const satisfies Record<
  EyeAccessory,
  (list: DrawList, head: Readonly<Matrix>, t: number) => void
>;

export function accessory(list: DrawList, head: Readonly<Matrix>, moment: AccessoryMoment) {
  if (moment.share < 1) ACCESSORIES[moment.kind](list, head, unit(moment.share));
}

/** The middle of the lid, where the first drop of a rain breaks. */
const LID = [0, -0.2, 2.16] as const;
const SPRAY = 6;

export function firstDrop(list: DrawList, head: Readonly<Matrix>, v: Readonly<ChannelValues>) {
  const path = v.weatherDrop;
  if (path <= 1) {
    raindrop(list, head, unit(path) * 0.79, LID[0], LID[1], LID[2] + 1.5, LID[2], 0.17);
    return;
  }
  // Past the landing: a ring on the lid and a crown of droplets thrown around it.
  const burst = unit((path - 1) * 5);
  const ring = 0.06 + 0.22 * burst;
  tint(
    place(list.add('splash', 'clear'), head, [LID[0], LID[1], LID[2] + 0.015], [ring, ring, 0.08]),
    WHITE,
    1 - burst
  );
  for (let i = 0; i < SPRAY; i += 1) {
    const angle = ((i + 0.5) * TURN) / SPRAY;
    const size = 0.075 * (1 - burst);
    place(
      list.add('drop', 'clear'),
      head,
      [
        LID[0] + 0.3 * burst * Math.cos(angle),
        LID[1] + 0.3 * burst * Math.sin(angle),
        LID[2] + 0.06 + 0.62 * burst * (1 - burst),
      ],
      size
    );
  }
}

/** The root of the nose, on the glass, between the eyes. */
const NOSE = [0, -0.72, 1.6] as const;

export function firstFlake(list: DrawList, head: Readonly<Matrix>, v: Readonly<ChannelValues>) {
  const path = unit(v.weatherFlake);
  const left = 1 - path;
  const sway = Math.sin(path * 540 * DEGREES) * left;
  place(
    list.add('flake'),
    head,
    [NOSE[0] - 0.56 * left + 0.12 * sway, NOSE[1] - 0.12 * left, NOSE[2] + 1.6 * left],
    0.19 * unit(path / 0.1),
    [0.5 * sway, path * 200 * DEGREES, 0.9 * left * sway]
  );
}
