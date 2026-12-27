/**
 * What a performance may never do, read on the very matrices the picture is drawn with: a joint
 * that opens, a part that stretches, a limb that goes through the body, a thing that crosses
 * it, a foot that slides, a jump between two pictures.
 *
 * The owner refused a first version for exactly that (2026-12-19). This is the gate.
 */
import { EM_PER_UNIT } from '../../framing';
import type { Matrix } from '../../matrix';
import { createDrawList, type DrawList, type PropName } from '../../scene/draws';
import { createEyeRig } from '../../../rig/runtime';
import type { Body } from '../anatomy';
import { allowedUnder, type Around, type Ball } from '../arm';
import { BONE_SIDE } from '../actor';
import type { Pointer } from '../hand';
import { createTheatre, type Theatre } from '../index';
import { onSide, rimOf, SIDES, type Side } from '../puppet';
import type { Scene } from '../scene';
import { carriedBy, dot, home, length, minus, plus, seen, times, type Vector } from '../space';
import { THICKNESS } from '../stage';
import { clearance, type Obstacle } from '../volume';

/** The worst a performance may do, in units of the model, degrees, or units a second. */
export const LIMITS = {
  /** A joint is one point: what is here is what numbers round off. */
  neck: 0.002,
  hip: 0.002,
  shoulder: 0.002,
  elbow: 0.002,
  wrist: 0.002,
  /** A part keeps its size and its shape. */
  length: 0.002,
  /** The collar of the body stays inside the head. */
  gap: 0.03,
  /** How far the legs and the neck sink, as a share of what they may. */
  sink: 1.02,
  arm: 0.025,
  hands: 0.012,
  feet: 0.035,
  floor: 0.01,
  thing: 0.03,
  puce: 0.08,
  /** Degrees an arm gave up because something stood in its way. */
  stopped: 31,
  /** Two feet on the floor whose middle still travels, in units a second. */
  slide: 0.7,
  /** How far a part goes between two pictures, then how much its speed changes. */
  jump: 0.36,
  jerk: 19,
} as const;
export type Fault = keyof typeof LIMITS;
/** The worst of each, and when. */
export type Report = Record<Fault, readonly [worst: number, at: number]>;

type Worst = [worst: number, at: number];
/** A report before anything went wrong. */
const noFault = (): Record<Fault, Worst> => ({
  neck: [0, 0],
  hip: [0, 0],
  shoulder: [0, 0],
  elbow: [0, 0],
  wrist: [0, 0],
  length: [0, 0],
  gap: [0, 0],
  sink: [0, 0],
  arm: [0, 0],
  hands: [0, 0],
  feet: [0, 0],
  floor: [0, 0],
  thing: [0, 0],
  puce: [0, 0],
  stopped: [0, 0],
  slide: [0, 0],
  jump: [0, 0],
  jerk: [0, 0],
});

const FRAME = 1 / 60;
const other = (side: Side): Side => (side === 'l' ? 'r' : 'l');

/** How far apart the two sides of a joint are, in the frame of the first. */
function apart(a: Readonly<Matrix>, b: Readonly<Matrix>, joint: Vector): Vector {
  const d = minus(carriedBy(b, joint), carriedBy(a, joint));
  return [
    a[0] * d[0] + a[4] * d[1] + a[8] * d[2],
    a[1] * d[0] + a[5] * d[1] + a[9] * d[2],
    a[2] * d[0] + a[6] * d[1] + a[10] * d[2],
  ];
}
const flat = (v: Vector) => Math.hypot(v[0], v[1]);

type Note = (fault: Fault, value: number) => void;

/** Reads one picture. */
function inspect({ actor }: Theatre, list: DrawList, note: Note) {
  const { anatomy, body, bones, posture, arms } = actor;
  const { header } = body.geometry;
  const { neck, legs, give } = anatomy.build;
  const at = (name: string): Readonly<Matrix> => {
    const i = header.bones.findIndex(bone => bone.name === name);
    return bones.subarray(i * 12, i * 12 + 12);
  };
  const trunk = body.volumes.body ? 'body' : 'head';

  if (neck) {
    const d = apart(at('body'), at('head'), neck);
    note('neck', Math.max(flat(d), d[2]));
    note('sink', -d[2] / Math.max(give.neck, 0.001));
    const head: Obstacle[] = [{ volume: body.volumes.head, frame: posture.head }];
    for (const p of body.collar) note('gap', clearance(head, seen(posture.torso, p)));
  }
  for (const side of SIDES) {
    const b = BONE_SIDE[side];
    if (legs && !anatomy.soft) {
      const d = apart(at(trunk), at(`foot.${b}`), onSide(legs.hip, side));
      note('hip', Math.max(flat(d), -d[2]));
      note('sink', d[2] / Math.max(give.legs, 0.001));
    }
    note('stopped', arms[side]?.lost ?? 0);
    const { shoulder, elbow, wrist } = header.joints;
    if (anatomy.arms !== 'limbs' || !shoulder || !elbow || !wrist) continue;
    note('shoulder', length(apart(at(trunk), at(`arm.${b}`), onSide(shoulder, side))));
    note('elbow', length(apart(at(`arm.${b}`), at(`forearm.${b}`), onSide(elbow, side))));
    note('wrist', length(apart(at(`forearm.${b}`), at(`hand.${b}`), onSide(wrist, side))));
  }
  sizes(actor, note);
  crossings(actor, list, note);
  if (legs) soles(actor, note);
}
type Actor = Theatre['actor'];

/** The three axes of every rigid part are one unit long, and square. */
function sizes({ anatomy, body, bones }: Actor, note: Note) {
  body.geometry.header.bones.forEach(({ name }, i) => {
    if (anatomy.soft ? !/^(arm|foot)/.test(name) : name === 'extra' || name === 'bow') return;
    const axis = (c: number): Vector => [
      bones[i * 12 + c],
      bones[i * 12 + 4 + c],
      bones[i * 12 + 8 + c],
    ];
    if (length(axis(0)) < 0.01) return;
    for (const c of [0, 1, 2]) {
      note('length', Math.abs(length(axis(c)) - 1));
      note('length', Math.abs(dot(axis(c), axis((c + 1) % 3))));
    }
  });
}

/** What a mug goes around: the obstacles, and the ring of a body that has one. */
function withRing({ body, carriers }: Actor, things: readonly Obstacle[]): readonly Obstacle[] {
  const { extra } = carriers;
  if (!body.volumes.extra) return things;
  return [
    ...things,
    {
      volume: body.volumes.extra,
      frame: {
        turn: [
          extra[0],
          extra[1],
          extra[2],
          extra[4],
          extra[5],
          extra[6],
          extra[8],
          extra[9],
          extra[10],
        ],
        at: [extra[3], extra[7], extra[11]],
      },
    },
  ];
}

/** Every solid thing a scene holds keeps its thickness clear of the body. */
function heldCrossings(actor: Actor, things: readonly Obstacle[], list: DrawList, note: Note) {
  const ring = withRing(actor, things);
  for (let i = 0; i < list.count; i += 1) {
    const { part, layer, place: m } = list.draws[i];
    const thick = THICKNESS[part];
    if (!thick || layer !== 'solid') continue;
    const size = Math.cbrt(
      Math.hypot(m[0], m[4], m[8]) * Math.hypot(m[1], m[5], m[9]) * Math.hypot(m[2], m[6], m[10])
    );
    if (size < 0.4) continue;
    const around: readonly Obstacle[] = part === ('mug' satisfies PropName) ? ring : things;
    const missing = thick * size - clearance(around, [m[3], m[7], m[11]]);
    note(part === 'chip' ? 'puce' : 'thing', missing);
  }
}

/** The balls of each arm keep clear of the body, but where the head may cover them. */
function armCrossings(
  balls: readonly (readonly Ball[] | null)[],
  things: readonly Around[],
  note: Note
) {
  for (const ball of balls.flatMap(side => side ?? []))
    for (const one of things) {
      const may = one.head ? ball.under : 0;
      if (may >= 9) continue;
      const hidden = one.head ? allowedUnder(one, ball.at, may) : 0;
      note('arm', ball.radius - hidden - clearance([one], ball.at));
    }
}

function crossings(actor: Actor, list: DrawList, note: Note) {
  const things: Around[] = actor.obstacles();
  heldCrossings(actor, things, list, note);
  const { body, arms } = actor;
  if (!body.arms) return;
  const left = arms.l ? body.arms.l.balls(arms.l) : null,
    right = arms.r ? body.arms.r.balls(arms.r) : null;
  armCrossings([left, right], things, note);
  for (const a of left ?? [])
    for (const b of right ?? []) note('hands', a.radius + b.radius - length(minus(a.at, b.at)));
}

function soles({ anatomy, body, posture }: Actor, note: Note) {
  const { legs } = anatomy.build;
  if (!legs) return;
  for (const side of SIDES) {
    const foot = posture.feet[side],
      next = posture.feet[other(side)],
      volume = body.volumes[`foot.${BONE_SIDE[other(side)]}`];
    if (!foot || !next) continue;
    for (const p of rimOf(legs, side, 12, 0.93)) {
      const at = seen(foot, p);
      note('floor', -at[2]);
      if (volume) note('feet', -clearance([{ volume, frame: next }], at));
    }
  }
}

/** Where the parts one watches are, seen from the body itself: a spin is not a jump. */
function parts({ anatomy, posture, arms }: Actor): readonly (Vector | null)[] {
  const { torso, head, feet } = posture;
  const { legs } = anatomy.build;
  const inside = (p: Vector) => home(torso, p);
  return [
    inside(seen(head, [0, -0.5, anatomy.marks.eyes])),
    ...SIDES.map(side => (arms[side] ? inside(arms[side].tip) : null)),
    ...SIDES.map(side =>
      feet[side] && legs ? inside(seen(feet[side], onSide(legs.foot, side))) : null
    ),
    seen(torso, [0, 0, anatomy.middle]),
  ];
}

/** The middle of two feet that both stand on the floor, or `null`. */
function standing({ anatomy, posture: { feet } }: Actor): Vector | null {
  const { legs } = anatomy.build;
  if (!legs || !feet.l || !feet.r) return null;
  const l = seen(feet.l, onSide(legs.foot, 'l')),
    r = seen(feet.r, onSide(legs.foot, 'r'));
  return l[2] < 0.004 && r[2] < 0.004 ? times(plus(l, r), 0.5) : null;
}

/** A caress, five pokes from the brow to the feet, then carried, shaken and dropped twice. */
export function byHand({ hand, actor }: Theatre, t: number) {
  const head = (): Pointer => {
    const [x, , high] = seen(actor.posture.head, [0, 0, actor.anatomy.marks.eyes]);
    return { x, high };
  };
  const POKES = [
    [3, 0.35, 0.55],
    [4.2, -0.6, 0],
    [5.4, 0.5, -0.3],
    [6.6, 0.1, -0.75],
    [7.8, -0.3, 0.5],
  ] as const;
  if (t < 2.2) {
    const { x, high } = head();
    hand.hover({ x: x + Math.sin(t * 5) * 0.45, high: high + 0.25 }, t);
  } else if (t < 2.2 + FRAME) hand.hover(null, t);
  for (const [when, x, up] of POKES)
    if (t >= when && t < when + FRAME) {
      const at = head();
      if (hand.press({ x: at.x + x, high: at.high + up })) hand.release();
    }
  for (const [from, shake] of [
    [10, 5.5],
    [16, 12],
  ] as const) {
    if (t >= from && t < from + 2.6) {
      const ease = Math.min((t - from) / 0.5, 1);
      hand.carry({ x: Math.cos((t - from) * 11) * shake * ease, high: t - from < 0.5 ? 3 : 0 });
    } else if (t >= from + 2.6 && t < from + 2.6 + FRAME) hand.drop();
  }
}

export interface Performance {
  /** A scene, or `null` for what the person's hand does instead. */
  readonly scene: Scene | null;
  readonly mirrored?: boolean;
  /** The scene it takes over from, and when. */
  readonly after?: readonly [scene: Scene, at: number];
  /** Told at every picture. */
  readonly watch?: (theatre: Theatre, t: number, list: DrawList) => void;
}

/** Plays it from beginning to end at sixty pictures a second, and reports the worst. */
export function review(body: Body, { scene, mirrored, after, watch }: Performance): Report {
  const list = createDrawList();
  const theatre = createTheatre(body, list);
  let seed = 11;
  const random = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
  const rig = createEyeRig({
    initial: { expression: 'neutral', styleId: 'billes', family: 'calm' },
    characterId: 'bip',
    random,
  });
  const report = noFault();
  let now = 0,
    t = 0,
    watching = false;
  const note: Note = (fault, value) => {
    if (watching && !(value <= report[fault][0])) report[fault] = [value, t];
  };
  let was: readonly (Vector | null)[] | null = null,
    speeds: readonly (Vector | null)[] | null = null,
    stood: Vector | null = null;
  const step = () => {
    now += FRAME;
    rig.setPose({
      expression: theatre.face ?? 'neutral',
      styleId: 'billes',
      family: 'calm',
    });
    rig.step(FRAME * 1000);
    const values = rig.values();
    list.clear();
    theatre.step({
      values,
      travel: {
        x: values.bodyX,
        y: values.bodyY * EM_PER_UNIT,
        roll: values.bodyRoll,
        sx: values.bodySx,
        sy: values.bodySy,
      },
      dt: FRAME,
    });
    theatre.furnish();
    inspect(theatre, list, note);
    const places = parts(theatre.actor),
      before = was,
      speedsBefore = speeds;
    speeds = before
      ? places.map((p, i) => {
          const old = before[i];
          return p && old ? times(minus(p, old), 1 / FRAME) : null;
        })
      : null;
    speeds?.forEach((v, i) => {
      if (!v) return;
      note('jump', length(v) * FRAME);
      const old = speedsBefore?.[i];
      if (old && t > 0.05) note('jerk', length(minus(v, old)));
    });
    was = places;
    const feet = standing(theatre.actor);
    if (feet && stood) note('slide', flat(minus(feet, stood)) / FRAME);
    stood = feet;
  };
  while (now < 0.5) step();
  if (after) {
    theatre.play(after[0], mirrored);
    for (let before = 0; before < after[1]; before += FRAME) step();
  }
  if (scene) theatre.play(scene, mirrored);
  // nobody sees an entrance begin
  if (scene?.begins === 'entrance') for (let i = 0; i < 3; i += 1) step();
  watching = true;
  const length_ = scene ? scene.length + 0.4 : 24;
  for (t = 0; t < length_; t += FRAME) {
    if (!scene) byHand(theatre, t);
    step();
    watch?.(theatre, t, list);
  }
  return report;
}

/** What a report refuses: a number that is not one is refused too. */
export const refused = (report: Report): readonly Fault[] =>
  (Object.keys(LIMITS) as Fault[]).filter(fault => !(report[fault][0] <= LIMITS[fault]));
