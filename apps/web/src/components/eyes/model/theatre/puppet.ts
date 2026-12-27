/**
 * A jointed toy. Every part is rigid and every joint is ONE point that both of its parts share:
 * nothing can stretch, nothing can come apart. The only play allowed is a part that sinks INTO
 * its neighbour (the legs and the neck), never out of it.
 *
 * The figure stands on its own soles: to lean, it rocks over one foot and the other leaves the
 * floor with it; to lift a foot, it shifts its weight first.
 */
import { DEGREES, mix, smooth, unit as share } from '../scene/curves';
import {
  after,
  blend,
  bowing,
  leaning,
  minus,
  pinned,
  plus,
  seen,
  shifted,
  spinning,
  times,
  turned,
  type Frame,
  type Turn,
  type Vector,
} from './space';

/** A side of the picture: the viewer's right is +X. */
export type Side = 'l' | 'r';
export const SIDES = ['l', 'r'] as const;
export const outwards = (side: Side) => (side === 'r' ? 1 : -1);
/** A point given on the viewer's right, on either side. */
export const onSide = (p: Vector, side: Side): Vector => [outwards(side) * p[0], p[1], p[2]];

export interface Sole {
  readonly half: number;
  readonly front: number;
  readonly back: number;
}
export interface Legs {
  /** Where the viewer's right leg turns, and the middle of its sole. */
  readonly hip: Vector;
  readonly foot: Vector;
  readonly sole: Sole;
}
export interface Build {
  /** Where the head turns, or `null` when the head is the body. */
  readonly neck: Vector | null;
  readonly legs: Legs | null;
  /** What a body without legs turns around. */
  readonly middle: Vector;
  /** How deep the legs and the neck may sink into the body. */
  readonly give: { readonly legs: number; readonly neck: number };
}

/** Swung forward, spread outwards (degrees), and how high its sole is wanted. */
export interface LegAsk {
  readonly pitch: number;
  readonly out: number;
  readonly lift: number;
}
export interface HeadAsk {
  readonly tilt: number;
  readonly nod: number;
  readonly yaw: number;
}
export interface Ask {
  /** Where it stands: to the viewer's right, away from the viewer, above the floor. */
  readonly at: Vector;
  readonly lean: number;
  readonly bow: number;
  readonly spin: number;
  /** 0: upright; 1: as low as its joints let it sink: on its legs, then on its neck. */
  readonly press: number;
  readonly sink: number;
  readonly legs: Readonly<Record<Side, LegAsk>>;
  readonly head: HeadAsk;
  /** Held by a point of its middle: it hangs from there, and its legs hang from it. Between 0
   * and 1, it is being put down. */
  readonly held: number;
  /** The height it is held by, or turns around while it falls. */
  readonly by: number;
}

export interface Posture {
  readonly torso: Frame;
  readonly head: Frame;
  readonly feet: Readonly<Partial<Record<Side, Frame>>>;
  /** How its head stands on its neck, and how far it bends over. */
  readonly own: HeadAsk;
  readonly bowed: number;
}

/** A sole is neither a rectangle nor an ellipse. */
const SQUARENESS = 2.35;
/** Points around a sole: what touches the floor when the foot rolls on it. */
export function rimOf({ foot, sole }: Legs, side: Side, count = 16, size = 1): readonly Vector[] {
  const middle = onSide(foot, side);
  return Array.from({ length: count }, (_, i) => {
    const angle = (i / count) * Math.PI * 2,
      x = Math.cos(angle),
      y = Math.sin(angle);
    const far = (Math.abs(x) ** SQUARENESS + Math.abs(y) ** SQUARENESS) ** (1 / SQUARENESS);
    return [
      middle[0] + (sole.half * size * x) / far,
      middle[1] + ((y < 0 ? sole.front : sole.back) * size * y) / far,
      0,
    ];
  });
}

/** Where its hip is when a leg turned like this stands at `base`, rolling on its sole. */
function standing(
  rim: readonly Vector[],
  hip: Vector,
  turn: Turn,
  flat: Turn,
  base: Vector
): Vector {
  const below = rim.map(p => turned(turn, minus(p, hip)));
  const low = Math.min(...below.map(p => p[2]));
  let total = 0,
    x = 0,
    y = 0;
  rim.forEach((p, i) => {
    const weight = Math.exp(-(below[i][2] - low) / 0.004),
      planted = turned(flat, p);
    total += weight;
    x += weight * (planted[0] - below[i][0]);
    y += weight * (planted[1] - below[i][1]);
  });
  return [base[0] + x / total, base[1] + y / total, -low];
}

/** Past these a body no longer stands flat on its soles: it goes over with them. */
const OVER = { lean: 15, bow: 42 } as const;
/** The furthest a raised foot makes the body rock, as a sine. */
const MOST_ROCK = 0.42;

const hung = (turn: Turn, pivot: Vector, at: Vector): Vector =>
  plus(plus(pivot, at), times(turned(turn, pivot), -1));

/** A body on two legs. */
function createWalker(legs: Legs, give: number) {
  const rims = { l: rimOf(legs, 'l'), r: rimOf(legs, 'r') };
  const hips = { l: onSide(legs.hip, 'l'), r: onSide(legs.hip, 'r') };
  const own = (ask: Ask, side: Side) =>
    after(leaning(-outwards(side) * ask.legs[side].out), bowing(-ask.legs[side].pitch));

  /** How much higher than its sole a hip must be for the leg to swing or lift as asked. */
  const height = (ask: Ask, side: Side) => {
    const turn = own(ask, side);
    const low = Math.min(...rims[side].map(p => turned(turn, minus(p, hips[side]))[2]));
    return Math.max(ask.legs[side].lift, 0) - low;
  };
  /** A foot that swings or lifts asks the body to rock over the other, as a person does. */
  const rocked = (ask: Ask, free: number) => {
    const more = (height(ask, 'r') - height(ask, 'l')) / (legs.hip[0] * 2);
    const sine = Math.min(Math.max(more, -MOST_ROCK), MOST_ROCK);
    const rock = (-Math.asin(sine) / DEGREES) * free;
    if (Math.abs(rock) <= 0.01) return ask.lean;
    return ask.lean + rock * (1 - share(ask.lean / rock));
  };

  return (ask: Ask): { torso: Frame; feet: Posture['feet'] } => {
    const flat = spinning(ask.spin),
      press = share(ask.press) * give;
    const air = smooth(ask.at[2] / 0.22),
      held = share(ask.held);
    const base: Vector = [ask.at[0], ask.at[1], 0];
    const lean = rocked(ask, (1 - air) * (1 - held));
    const body = after(after(leaning(lean), bowing(ask.bow)), flat);
    /** A leg that follows the body by this much: none, its sole stays flat. */
    const legTurn = (side: Side, follow: number) =>
      after(after(after(leaning(lean * follow), bowing(ask.bow * follow)), flat), own(ask, side));
    const over = Math.max(
      smooth((Math.abs(lean) - OVER.lean) / 20),
      smooth((Math.abs(ask.bow) - OVER.bow) / 18),
      air * 0.85,
      held
    );
    const hipOf = (side: Side) => plus(hips[side], [0, 0, press]);
    const stood = (side: Side) => standing(rims[side], hips[side], legTurn(side, over), flat, base);
    const standingOn = { l: stood('l'), r: stood('r') };
    const left = minus(standingOn.l, turned(body, hipOf('l'))),
      right = minus(standingOn.r, turned(body, hipOf('r')));
    // it stands on the foot that carries it higher, and passes smoothly from one to the other;
    // in the air neither carries it, it is between the two
    const which = mix(smooth(0.5 + (right[2] - left[2]) / 0.012), 0.5, air);
    const carried = blend(left, right, which);
    const at: Vector = [carried[0], carried[1], Math.max(left[2], right[2]) + ask.at[2]];
    const torso: Frame = {
      turn: body,
      at: held > 0 ? blend(at, hung(body, [0, 0, ask.by], ask.at), smooth(held)) : at,
    };
    const feet: Partial<Record<Side, Frame>> = {};
    for (const side of SIDES) {
      const hip = seen(torso, hipOf(side));
      const high = hip[2] - ask.at[2] - standingOn[side][2];
      // the foot that left the floor goes with the body
      const follow = Math.max(over, 0.65 * smooth((high - 0.012) / 0.08));
      feet[side] = pinned(legTurn(side, follow), hips[side], hip);
    }
    return { torso, feet };
  };
}

/** A body without legs turns around its middle, or around the point it is held by. */
const floating = (middle: Vector) => (ask: Ask) => {
  const turn = after(after(leaning(ask.lean), bowing(ask.bow)), spinning(ask.spin));
  const at = blend(
    hung(turn, middle, ask.at),
    hung(turn, [0, 0, ask.by], ask.at),
    smooth(ask.held)
  );
  return { torso: { turn, at }, feet: {} };
};

export function createPuppet(build: Build) {
  const stand = build.legs ? createWalker(build.legs, build.give.legs) : floating(build.middle);
  return (ask: Ask): Posture => {
    const { torso, feet } = stand(ask);
    let head = torso;
    if (build.neck) {
      const { tilt, nod, yaw } = ask.head;
      const turn = after(torso.turn, after(after(leaning(tilt), bowing(nod)), spinning(yaw)));
      const sunk: Vector = [0, 0, -share(ask.sink) * build.give.neck];
      head = pinned(turn, build.neck, seen(torso, plus(build.neck, sunk)));
    }
    return { torso, head, feet, own: ask.head, bowed: ask.bow };
  };
}
export type Puppet = ReturnType<typeof createPuppet>;

/** The whole figure, moved as one block. */
export function movedBy(posture: Posture, by: Vector): Posture {
  const { torso, head, feet } = posture;
  const body = shifted(torso, by);
  return {
    ...posture,
    torso: body,
    head: head === torso ? body : shifted(head, by),
    feet: { l: feet.l && shifted(feet.l, by), r: feet.r && shifted(feet.r, by) },
  };
}

const STILL_LEG: LegAsk = { pitch: 0, out: 0, lift: 0 };
/** Standing at its place, facing the viewer. */
export const STANDING: Ask = {
  at: [0, 0, 0],
  lean: 0,
  bow: 0,
  spin: 0,
  press: 0,
  sink: 0,
  held: 0,
  by: 1,
  head: { tilt: 0, nod: 0, yaw: 0 },
  legs: { l: STILL_LEG, r: STILL_LEG },
};
