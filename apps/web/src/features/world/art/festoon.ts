/**
 * Strings of lights: the terrace's festoon, and the ones the language quarter hangs from its roofs,
 * round its bandstand and its tourist office, and on its gate's pennant line (owner's request,
 * 21 Nov: « des guirlandes illuminées, comme sur le bord de la terrasse »).
 *
 * A string is hung from hook to hook, each span sagging under its own weight, a bulb hanging from
 * the wire every so often, its colours in turn. Every position is measured in the frame of the prop
 * that carries the string, so that its artwork and its glow at night (`atmosphere.ts`) read the
 * same bulbs. A string is drawn once on its prop's cached sprite and never moves: the resting
 * image stays free.
 */
import type { Point } from '../types';

/** A point of a prop's own frame, in tiles: along x, along y, and up. */
export interface Hook {
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

/** A bulb under its wire, and which of `BULB_COLOURS` it shows. */
export interface Bulb extends Hook {
  readonly hue: number;
}

/** A string hung from hook to hook: how far each span sags, and about how far apart its bulbs. */
export interface Festoon {
  readonly hooks: readonly Hook[];
  readonly sag: number;
  readonly spacing: number;
}

/** The bulbs' colours, in the order they come along a string. */
export const BULB_COLOURS = ['#ffd66b', '#ff9d6b', '#fff3c4', '#8fd6c9'] as const;
/** A bulb whose string is switched off. */
const BULB_OFF = '#8fa19a';
const WIRE = '#2a3a3d';
/** How far a bulb hangs under its wire. */
export const BULB_DROP = 0.09;

/** The point `t` of the way along a span hung from `a` to `b`, sagging `sag` at its middle. */
export function spanPoint(a: Hook, b: Hook, sag: number, t: number): Hook {
  return {
    x: a.x + (b.x - a.x) * t,
    y: a.y + (b.y - a.y) * t,
    z: a.z + (b.z - a.z) * t - sag * 4 * t * (1 - t),
  };
}

/**
 * The bulbs of one span cut into `gaps` equal gaps: one under each inner point, none at the
 * hooks, their colours in turn from `first`.
 */
export function spanBulbs(a: Hook, b: Hook, sag: number, gaps: number, first = 0): Bulb[] {
  return Array.from({ length: gaps - 1 }, (_, i) => {
    const point = spanPoint(a, b, sag, (i + 1) / gaps);
    return { ...point, z: point.z - BULB_DROP, hue: (first + i) % BULB_COLOURS.length };
  });
}

function reach(a: Hook, b: Hook): number {
  return Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z);
}

/** How many gaps a span cuts into for its bulbs to stand about `spacing` apart. */
function gapsOf(a: Hook, b: Hook, spacing: number): number {
  return Math.max(2, Math.round(reach(a, b) / spacing));
}

/** Every bulb of a string, span after span, their colours running on from one span to the next. */
export function festoonBulbs(festoon: Festoon): Bulb[] {
  const bulbs: Bulb[] = [];
  for (let i = 1; i < festoon.hooks.length; i++) {
    const a = festoon.hooks[i - 1],
      b = festoon.hooks[i];
    bulbs.push(...spanBulbs(a, b, festoon.sag, gapsOf(a, b, festoon.spacing), bulbs.length));
  }
  return bulbs;
}

/**
 * The hooks of a string run along a line (a roof's edge, an eave), one at each of its corners and
 * more between them, so that no span is much longer than `swag`.
 */
export function hooksAlong(line: readonly Hook[], swag: number): Hook[] {
  const hooks: Hook[] = line.length ? [line[0]] : [];
  for (let i = 1; i < line.length; i++) {
    const a = line[i - 1],
      b = line[i],
      spans = Math.max(1, Math.round(reach(a, b) / swag));
    for (let k = 1; k <= spans; k++) hooks.push(spanPoint(a, b, 0, k / spans));
  }
  return hooks;
}

/** One bulb on the sprite: its socket, its glass, the glint on it. */
export function paintBulb(
  c: CanvasRenderingContext2D,
  point: Point,
  hue: number,
  lit: boolean
): void {
  c.fillStyle = WIRE;
  c.fillRect(point.x - 0.9, point.y - 3.4, 1.8, 1.8);
  c.fillStyle = lit ? BULB_COLOURS[hue % BULB_COLOURS.length] : BULB_OFF;
  c.beginPath();
  c.ellipse(point.x, point.y, 2.3, 2.7, 0, 0, Math.PI * 2);
  c.fill();
  c.fillStyle = 'rgba(255,255,255,.7)';
  c.beginPath();
  c.ellipse(point.x - 0.7, point.y - 0.9, 0.7, 0.9, 0, 0, Math.PI * 2);
  c.fill();
}

/** Steps of the wire drawn along one span. */
const WIRE_STEPS = 10;

/**
 * A string on its prop's sprite: the wire sagging from hook to hook, a nail at each hook, its
 * bulbs, lit unless its owner switched them off. `place` takes a point of the prop's frame onto the
 * sprite.
 */
export function paintFestoon(
  c: CanvasRenderingContext2D,
  place: (at: Hook) => Point,
  festoon: Festoon,
  lit: boolean
): void {
  const { hooks, sag } = festoon;
  c.save();
  c.strokeStyle = WIRE;
  c.lineWidth = 0.7;
  c.beginPath();
  for (let i = 1; i < hooks.length; i++)
    for (let step = 0; step <= WIRE_STEPS; step++) {
      const at = place(spanPoint(hooks[i - 1], hooks[i], sag, step / WIRE_STEPS));
      if (step) c.lineTo(at.x, at.y);
      else c.moveTo(at.x, at.y);
    }
  c.stroke();
  c.fillStyle = WIRE;
  for (const hook of hooks) {
    const at = place(hook);
    c.fillRect(at.x - 0.8, at.y - 0.8, 1.6, 1.6);
  }
  for (const bulb of festoonBulbs(festoon)) paintBulb(c, place(bulb), bulb.hue, lit);
  c.restore();
}
