/**
 * The stage a scene plays on: where things stand, what they go around, what a hand holds.
 *
 * Everything a scene says is in ITS room. When the companion stands at the edge of the screen
 * the scene is played in a mirror: the room is the same for the scene, and what is drawn, the
 * places as the things, is on the other side.
 */
import { seenSize, VIEWER } from '../framing';
import { identity, type Matrix } from '../matrix';
import { DEGREES } from '../scene/curves';
import { frameAt, tint, type DrawList, type PropName } from '../scene/draws';
import { easedInto, type Actor } from './actor';
import { createFit, type Place } from './fit';
import type { Player } from './player';
import { STANDING, type Side } from './puppet';
import type { HeldOptions, Stage, ThingOptions } from './scene';
import { carriedBy, length, minus, seen, times, type Frame, type Vector } from './space';
import { pushedOut, type Obstacle } from './volume';
import { carried, sameTurn, type Moving } from './weight';

/** Half the thickness of what is solid enough to go around the body, around its origin. */
export const THICKNESS: Readonly<Partial<Record<PropName, number>>> = {
  mug: 0.105,
  can: 0.11,
  chip: 0.13,
};
/** Below this a thing is not worth drawing. */
const UNSEEN = 0.004;
/** What a scene moves and has not shown for this long, in seconds, comes back where it is asked. */
const UNSEEN_FOR = 0.12;

const ROOM: Readonly<Matrix> = identity();
/** A place of the scene as a point of its room, and back: the room looks away from the viewer. */
const inRoom = (p: Place): Vector => [p[0], -p[2], p[1]];
const outOf = (p: Vector): Place => [p[0], p[2], -p[1]];

/** Where a place of the room is seen: to the right of the middle, above the ground. */
export function onPicture([x, high, near]: Place): readonly [x: number, high: number] {
  const k = seenSize(-near);
  return [x * k, VIEWER.eye + (high - VIEWER.eye) * k];
}

/** The same transform seen in the mirror: both what it turns and what it turns into. */
function reflected(out: Matrix, m: Readonly<Matrix>): Matrix {
  for (let row = 0; row < 3; row += 1)
    for (let column = 0; column < 4; column += 1)
      out[row * 4 + column] = m[row * 4 + column] * ((row === 0) !== (column === 0) ? -1 : 1);
  return out;
}

const sizeOf = (scale: ThingOptions['scale']) =>
  typeof scale === 'object' ? Math.cbrt(scale[0] * scale[1] * scale[2]) : (scale ?? 1);

/** Where a ring that turns around the body is: a mug goes around it too. */
const ringOf = (m: Readonly<Matrix>): Frame => ({
  turn: [m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]],
  at: [m[3], m[7], m[11]],
});

export interface StageKeeper {
  readonly stage: Stage;
  /** Whether the scene is played facing the other side. */
  mirrored: boolean;
}

export function createStage(actor: Actor, player: Player, list: DrawList): StageKeeper {
  const { anatomy, body, carriers } = actor;
  const fitted = createFit(anatomy, body.trunk);
  const flipped = { torso: identity(), head: identity(), extra: identity() };
  let mirror = false;
  /** What the scene in progress remembers: another one starts with nothing. */
  const marks = new Map<string, Place>();
  /** What the scene moves by itself, and what each was last asked, and when. */
  const moved = new Map<string, Moving & { asked: number; at: number }>();
  let playing = -1;
  const remembered = () => {
    if (playing === player.performances) return;
    marks.clear();
    moved.clear();
    playing = player.performances;
  };

  const carrier = (name: keyof typeof flipped) =>
    mirror ? reflected(flipped[name], carriers[name]) : carriers[name];
  /** A point of the scene's room in the real one; the mirror is its own way back. */
  const across = (p: Vector): Vector => (mirror ? [-p[0], p[1], p[2]] : p);

  const place = (part: PropName, carried: Readonly<Matrix>, at: Vector, o: ThingOptions) => {
    const draw = list.add(part, o.clear ? 'clear' : 'solid');
    const [x, y, z] = o.turn ?? [0, 0, 0];
    frameAt(draw.place, carried, at, [x * DEGREES, y * DEGREES, z * DEGREES], o.scale ?? 1);
    if (mirror) for (let i = 0; i < 4; i += 1) draw.place[i] *= -1;
    if (o.colour || o.solid !== undefined) tint(draw, o.colour ?? [1, 1, 1], o.solid ?? 1);
    if (o.beat) draw.beat.set(o.beat);
  };

  /** A thing goes around the body, as a hand does. */
  const around = (part: PropName, at: Vector, o: ThingOptions): Vector => {
    const thick = o.on || o.clear ? 0 : (THICKNESS[part] ?? 0);
    // Puce stands where her own scene put her, already clear of the body
    if (!thick || part === 'chip') return at;
    const things: Obstacle[] = actor.obstacles();
    const ring = body.volumes.extra;
    if (ring && part === 'mug') things.push({ volume: ring, frame: ringOf(carriers.extra) });
    return across(pushedOut(things, across(at), thick * sizeOf(o.scale) + 0.01, 6));
  };

  const hand = (side: Side): { at: Place; way: Place } => {
    const real: Side = mirror ? (side === 'l' ? 'r' : 'l') : side;
    const arm = actor.arms[real];
    if (arm) {
      const way = minus(arm.tip, arm.elbow);
      return {
        at: outOf(across(arm.tip)),
        way: outOf(across(times(way, 1 / Math.max(length(way), 1e-6)))),
      };
    }
    // without hands, what it would hold floats beside its cheek
    const out = side === 'r' ? 1 : -1,
      m = carrier('head');
    const at = carriedBy(m, [out * anatomy.half * 0.82, -0.35, anatomy.marks.eyes + 0.2]);
    return { at: outOf(at), way: [out, 0, 0] };
  };

  const stage: Stage = {
    get t() {
      return player.time;
    },
    k: (name, rest) => player.read(name, rest),
    card: anatomy,
    get torso() {
      return carrier('torso');
    },
    get head() {
      return carrier('head');
    },
    get extra() {
      return carrier('extra');
    },
    on: (part, at) => outOf(carriedBy(carrier(part), inRoom(at))),
    fit: fitted,
    clear: (p, radius) => outOf(across(pushedOut(actor.obstacles(), across(inRoom(p)), radius, 6))),
    weighed(name, asked, mass, turns = false) {
      remembered();
      const now = player.time,
        one = moved.get(name);
      // what was not there the picture before is simply where it is asked
      if (!one || now < one.at || now - one.at > UNSEEN_FOR) {
        moved.set(name, { x: asked, v: 0, asked, at: now });
        return asked;
      }
      if (now > one.at) {
        const round = turns ? sameTurn(one.asked, asked) : 0;
        one.x += round;
        carried(one, one.asked + round, asked, now - one.at, mass);
        one.asked = asked;
        one.at = now;
      }
      return one.x;
    },
    mark(name, until, find) {
      remembered();
      const known = marks.get(name);
      if (known && player.time >= until) return known;
      const found = find();
      marks.set(name, found);
      return found;
    },
    put(part, at, o = {}) {
      if (sizeOf(o.scale) < UNSEEN) return at;
      const where = around(part, inRoom(o.own ? at : fitted(at)), o);
      place(part, o.on ?? ROOM, where, o);
      return outOf(where);
    },
    hand,
    mouth(bow, nod) {
      const { neck, front, marks } = anatomy;
      const posture = body.puppet({
        ...STANDING,
        bow: bow + (neck ? 0 : nod * 0.6),
        head: { ...STANDING.head, nod: neck ? easedInto(nod, neck.nod) : 0 },
      });
      return outOf(seen(posture.head, [0, -front, marks.mouth]));
    },
    held(part, side, o: HeldOptions = {}) {
      const { at, way } = hand(side);
      const flat = Math.max(Math.hypot(way[0], way[2]), 0.2),
        far = (o.out ?? 0) / flat;
      const where: Place = [
        at[0] + way[0] * far,
        at[1] + (o.up ?? 0),
        at[2] + way[2] * far + (o.near ?? 0),
      ];
      if (sizeOf(o.scale) >= UNSEEN) place(part, ROOM, inRoom(where), o);
      return where;
    },
  };
  return {
    stage,
    get mirrored() {
      return mirror;
    },
    set mirrored(value) {
      mirror = value;
    },
  };
}
