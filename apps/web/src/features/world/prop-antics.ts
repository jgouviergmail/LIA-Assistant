/**
 * How an object moves when it is poked, brushed past or carried off: a pure function of
 * the response's phase, applied to the object's own baked sprite about its foot. No new
 * texture, no timer, no state: the object is the same picture, moved for a moment.
 */
import type { CosmeticFrame } from './cosmetic-effects';
import { project } from './geometry';
import { treeStature, treeStyleOf } from './tree-catalogue';
import type { Point, PropKind, WorldProp } from './types';

/** A sprite moved about its foot, in scene pixels and radians. */
export interface Motion {
  x: number;
  y: number;
  /** Rotation about the foot. */
  turn: number;
  /** Shear about the foot: a rooted thing leans, its foot stays where it stands. */
  lean: number;
  sx: number;
  sy: number;
}
export const STILL: Readonly<Motion> = Object.freeze({
  x: 0,
  y: 0,
  turn: 0,
  lean: 0,
  sx: 1,
  sy: 1,
});
export type Antic = 'hop' | 'shake' | 'squash' | 'sway' | 'spin' | 'tip' | 'bob';
export type Burst =
  | 'dust'
  | 'leaves'
  | 'stars'
  | 'drops'
  | 'bug'
  | 'eyes'
  | 'spores'
  | 'sparks'
  | 'feathers';
/** What each pokeable kind does, and what flies off it. */
export const NUDGES: Partial<Record<PropKind, { antic: Antic; burst: Burst }>> = {
  rock: { antic: 'hop', burst: 'bug' },
  log: { antic: 'shake', burst: 'bug' },
  shrub: { antic: 'squash', burst: 'eyes' },
  tallgrass: { antic: 'sway', burst: 'leaves' },
  mushrooms: { antic: 'squash', burst: 'spores' },
  pathlight: { antic: 'sway', burst: 'sparks' },
  parasol: { antic: 'spin', burst: 'leaves' },
  wheelbarrow: { antic: 'tip', burst: 'dust' },
  waterlily: { antic: 'bob', burst: 'drops' },
  stanchion: { antic: 'sway', burst: 'stars' },
  costumerack: { antic: 'sway', burst: 'feathers' },
  bottles: { antic: 'shake', burst: 'stars' },
  dumbbells: { antic: 'hop', burst: 'dust' },
  mirror: { antic: 'shake', burst: 'stars' },
  sink: { antic: 'shake', burst: 'drops' },
  nightstand: { antic: 'hop', burst: 'dust' },
  sidetable: { antic: 'hop', burst: 'dust' },
};
/** What sways when somebody walks through it, and how. */
export const BRUSHES: Partial<Record<PropKind, Antic>> = {
  tallgrass: 'sway',
  flowers: 'sway',
  shrub: 'sway',
  mushrooms: 'squash',
};

const TAU = Math.PI * 2;
const ease = (p: number) => p * p * (3 - 2 * p);
const clamp = (p: number) => Math.max(0, Math.min(1, p));
/** A quick attack so that nothing jumps on its first frame. */
const attack = (p: number, over = 0.06) => clamp(p / over);

const ANTICS: Record<Antic, (p: number, size: number) => Partial<Motion>> = {
  hop: p => {
    const bounce = Math.abs(Math.sin(p * Math.PI * 2)) * (1 - p);
    return { y: -7 * bounce, sy: 1 + 0.07 * bounce - 0.06 * Math.max(0, 0.12 - bounce) };
  },
  shake: p => ({
    x: Math.sin(p * 56) * 1.7 * (1 - p) * attack(p),
    turn: Math.sin(p * 41) * 0.035 * (1 - p),
  }),
  squash: p => {
    const spring = Math.exp(-5 * p) * Math.cos(p * 24) * attack(p);
    return { sy: 1 - 0.3 * spring, sx: 1 + 0.16 * spring };
  },
  sway: (p, size) => ({
    lean: Math.sin(p * TAU * 2) * 0.2 * size * (1 - p) ** 1.5 * attack(p),
  }),
  spin: p => ({ sx: Math.cos(TAU * 2 * ease(p)), y: -3 * Math.sin(p * Math.PI) }),
  tip: p => ({
    turn: 0.34 * Math.sin(Math.PI * ease(clamp(p / 0.8))) + Math.sin(p * 60) * 0.02 * (1 - p),
  }),
  bob: p => ({
    y: Math.sin(p * TAU * 2) * 2.2 * (1 - p),
    sy: 1 - 0.14 * Math.sin(p * TAU * 2) * (1 - p),
  }),
};
const motion = (part: Partial<Motion>): Motion => ({ ...STILL, ...part });

/** The plastic flamingo spins on its wire leg like a weathervane, then rings to rest. */
function flamingoSpin(p: number): Motion {
  const turning = clamp(p / 0.62);
  return motion({
    sx: Math.cos(TAU * 3 * ease(turning)),
    y: -6 * Math.sin(clamp(p / 0.2) * Math.PI),
    turn: p > 0.62 ? Math.sin((p - 0.62) * 34) * 0.13 * (1 - p) : 0,
  });
}
/**
 * The gnome plays dead: it tips over stiffly, like the statue it claims to be, lies
 * there, then springs back up as if nothing had happened.
 */
export function gnomeTopple(p: number): Motion {
  if (p < 0.08) return motion({ turn: Math.sin((p / 0.08) * Math.PI) * -0.08 });
  if (p < 0.2) {
    const fall = ease((p - 0.08) / 0.12);
    return motion({ turn: fall * 1.5 });
  }
  if (p < 0.72) {
    const rest = (p - 0.2) / 0.52;
    // One small bounce on landing, then perfectly still: statues do not breathe.
    return motion({ turn: 1.5 - Math.max(0, Math.sin(rest * 9)) * 0.12 * Math.exp(-rest * 9) });
  }
  if (p < 0.84) {
    const up = (p - 0.72) / 0.12;
    return motion({ turn: 1.5 * (1 - ease(up)), y: -9 * Math.sin(up * Math.PI) });
  }
  return motion({ turn: Math.sin((p - 0.84) * 60) * 0.1 * (1 - p) * 6 });
}
/** A shaken trunk: the crown leans hard both ways and settles. */
export function treeShake(p: number): number {
  return Math.sin(p * 46) * 0.05 * (1 - p) ** 2 * attack(p, 0.04);
}
/** A rocked boat: how many times its own gentle rocking, fading as the water calms. */
export function boatHeave(p: number): number {
  return 1 + 7 * (1 - p) ** 2 * attack(p, 0.05);
}

const BESPOKE: Partial<Record<CosmeticFrame['action'], (p: number, prop: WorldProp) => Motion>> = {
  flamingo: flamingoSpin,
  gnome: gnomeTopple,
  hive: p => motion(p < 0.3 ? ANTICS.shake(p / 0.3, 1) : {}),
  scarecrow: p => motion({ lean: Math.sin(p * TAU * 5) * 0.07 * (1 - p) * attack(p) }),
  birdbath: p => motion(p < 0.35 ? ANTICS.shake(p / 0.35, 1) : {}),
  trunk: p => motion(p < 0.16 ? ANTICS.hop(p / 0.16, 1) : {}),
  vegetable: p => motion(p < 0.3 ? { x: Math.sin(p * 90) * 0.9 } : {}),
  frog: p => motion(ANTICS.bob(clamp(p * 2.4), 1)),
  nudge: (p, prop) => {
    const nudge = NUDGES[prop.kind];
    // Tall things lean less for the same push; small ones may sway freely.
    return motion(nudge ? ANTICS[nudge.antic](p, Math.min(1, 1.1 / prop.height)) : {});
  },
};

/** The movement of a poked object at this phase of its response; null when it holds still. */
export function reactionMotion(prop: WorldProp, frame: CosmeticFrame | undefined): Motion | null {
  if (!frame || frame.phase <= 0 || frame.phase >= 1) return null;
  const move = BESPOKE[frame.action];
  return move ? move(frame.phase, prop) : null;
}
/** The lighter movement of what a passer-by brushes against. */
export function brushMotion(prop: WorldProp, phase: number | undefined): Motion | null {
  const antic = BRUSHES[prop.kind];
  if (!antic || phase === undefined || phase <= 0 || phase >= 1) return null;
  const move = motion(ANTICS[antic](phase, Math.min(1, 0.8 / prop.height)));
  // Half the travel of a deliberate poke: a brush, not a shove.
  return {
    x: move.x / 2,
    y: move.y / 2,
    turn: move.turn / 2,
    lean: move.lean / 2,
    sx: 1 + (move.sx - 1) / 2,
    sy: 1 + (move.sy - 1) / 2,
  };
}

/** The share of a tree's drawn height, from its foot, that is shaken when clicked. */
export const TRUNK_SHARE = 0.4;
/**
 * Whether a pixel on a tree's sprite is low enough to be its trunk. A tree is shaken by
 * its trunk; its crown is sky to walk under, and a click there is a place to go.
 */
export function onTreeTrunk(tree: WorldProp, pixel: Point): boolean {
  const foot = project({ x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 });
  return pixel.y >= foot.y - treeStature(treeStyleOf(tree)).tall * TRUNK_SHARE;
}
