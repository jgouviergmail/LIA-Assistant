/**
 * An arm of constant length. Shoulder, elbow and wrist are fixed points of the parts they join.
 * It is posed by angles, or it aims at a place: what is out of reach is reached towards, never
 * stretched to. Before crossing anything, it stops.
 */
import { smooth, unit as share } from '../scene/curves';
import { onSide, outwards, type Side } from './puppet';
import {
  after,
  arcTo,
  around,
  AT_REST,
  blend,
  bowing,
  cross,
  dot,
  home,
  leaning,
  length,
  minus,
  pinned,
  plus,
  seen,
  spinning,
  times,
  towards,
  turned,
  unit,
  type Frame,
  type Vector,
} from './space';
import { clearance, pushedOut, wayOut, type Obstacle, type Volume } from './volume';

export interface ArmBuild {
  readonly shoulder: Vector;
  readonly elbow: Vector;
  readonly wrist: Vector;
  readonly tip: Vector;
  /** Half the thickness of the sleeve, of the forearm and of the hand. */
  readonly girth: Vector;
  /** Where the middle of the hand is, from the elbow (0) to its end (1). */
  readonly palm: number;
}
/** Raised outwards, brought forward, bent, the bend turned towards the viewer, the wrist. */
export interface ArmAsk {
  readonly raise: number;
  readonly forward: number;
  readonly bend: number;
  readonly twist: number;
  readonly wrist: number;
}
export interface Grip {
  readonly at: Vector;
  /** How much of the way to it the hand goes, from 0 to 1. */
  readonly hold: number;
}
export interface ArmPose {
  readonly upper: Frame;
  readonly lower: Frame;
  readonly hand: Frame;
  readonly elbow: Vector;
  /** The middle of the hand, and its end. */
  readonly palm: Vector;
  readonly tip: Vector;
  /** 1 when it does all it is asked, less when something stood in its way, and how many
   * degrees that cost. */
  readonly free: number;
  readonly lost: number;
}
/** What an arm goes around: a head of its own may hide the top of it, as it does at rest. */
export interface Around extends Obstacle {
  readonly head?: boolean;
}

/** How much of each ball of the arm the head may cover: the shoulder already stands under it. */
const UNDER_HEAD = [9, 9, 0.16, 0.05, 0] as const;
const ANYTHING = 9;
/**
 * How much more it may cover from above: what goes up into its underside is behind its chin,
 * nobody sees it; what would go through its cheek shows at once.
 */
const BY_ITS_CHIN = 0.2;
export function allowedUnder(head: Obstacle, at: Vector, own: number): number {
  const out = wayOut([{ ...head, frame: AT_REST }], home(head.frame, at), 0.03);
  return own + BY_ITS_CHIN * share((-out[2] - 0.45) / 0.25);
}

/** An arm asked to aim rests on what it meets; one posed by angles barely touches it. */
const SLACK = { posed: 0.004, aiming: 0.02 } as const;

const TILTS = [-16, -12, -8, -4, 0, 4, 8, 12, 16] as const;
const YAWS = 24;
/** Nothing is in its way. */
const UNBOUND = 170;

/** The two directions of an arm: from the shoulder to the elbow, then to the end of the hand. */
type Directions = readonly [Vector, Vector];
export interface Ball {
  readonly at: Vector;
  readonly radius: number;
  readonly under: number;
}

export function createArm(build: ArmBuild, side: Side) {
  const out = outwards(side);
  const shoulder = onSide(build.shoulder, side),
    elbow = onSide(build.elbow, side),
    wrist = onSide(build.wrist, side),
    tip = onSide(build.tip, side);
  const upper = length(minus(elbow, shoulder)),
    lower = length(minus(tip, elbow));
  const hanging: Directions = [unit(minus(elbow, shoulder)), unit(minus(tip, elbow))];
  const [sleeve, forearm, hand] = build.girth;
  /** Where the elbow of an arm that reaches goes: outwards, backwards and down. */
  const hint = unit([out * 0.75, 0.3, -0.55]);
  let room: readonly number[] | null = null,
    caps: readonly (readonly number[])[] | null = null,
    gave = 1,
    swivel = 0;

  /** The arm as five balls, in the frame of the trunk. */
  const balls = ([u1, u2]: Directions): readonly (readonly [Vector, number])[] => {
    const bent = plus(shoulder, times(u1, upper)),
      far = lower * build.palm;
    return [
      [plus(shoulder, times(u1, upper * 0.8)), sleeve * 0.92],
      [bent, sleeve],
      [plus(bent, times(u2, far * 0.3)), forearm],
      [plus(bent, times(u2, far * 0.66)), forearm],
      [plus(bent, times(u2, far)), hand],
    ];
  };
  /** How deep one ball goes into one thing, what may hide it left out. */
  const into = (one: Around, at: Vector, radius: number, i: number) => {
    let may: number = one.head ? UNDER_HEAD[i] : i === 0 ? ANYTHING : 0;
    if (may >= ANYTHING) return -ANYTHING;
    const missing = radius - clearance([one], at);
    if (one.head && missing > may) may = allowedUnder(one, at, may);
    return missing - may;
  };
  const depth = (torso: Frame, things: readonly Around[], directions: Directions) => {
    let worst = -ANYTHING;
    balls(directions).forEach(([p, r], i) => {
      const at = seen(torso, p),
        radius = Math.min(r, room ? room[i] : ANYTHING);
      for (const one of things) worst = Math.max(worst, into(one, at, radius, i));
    });
    return worst;
  };

  const posed = (ask: ArmAsk): Directions => {
    const lift = after(leaning(-out * ask.raise), bowing(-ask.forward));
    const bend = after(around(hanging[0], out * ask.twist), leaning(-out * ask.bend));
    return [turned(lift, hanging[0]), turned(after(lift, bend), hanging[1])];
  };

  /** The place the hand really goes to: it is the goal that moves out of the body, never the
   * hand that goes into it. */
  const goalOf = (torso: Frame, from: Directions, grip: Grip, things: readonly Around[]) => {
    const end = plus(plus(shoulder, times(from[0], upper)), times(from[1], lower));
    let goal = blend(end, home(torso, grip.at), share(grip.hold));
    for (let i = 0; i < 3; i += 1) {
      const way = unit(minus(minus(goal, shoulder), times(hint, upper)));
      const ball = minus(goal, times(way, lower * (1 - build.palm)));
      const clear = home(torso, pushedOut(things, seen(torso, ball), hand + 0.012, 3));
      goal = plus(goal, minus(clear, ball));
    }
    return goal;
  };

  /** The elbow turns around the arm until nothing is in its way, never far from where it was. */
  const aimed = (torso: Frame, goal: Vector, things: readonly Around[], dt: number): Directions => {
    const aim = minus(goal, shoulder),
      way = unit(aim);
    const least = Math.abs(upper - lower) + 0.03,
      most = upper + lower - 0.002;
    const far = Math.min(Math.max(length(aim), least), most);
    const along = Math.min(
      Math.max((upper * upper - lower * lower + far * far) / (2 * far), -upper),
      upper
    );
    const aside = Math.sqrt(Math.max(upper * upper - along * along, 0));
    const hinted = minus(hint, times(way, dot(hint, way)));
    const a = unit(length(hinted) < 0.05 ? cross(way, [0, 1, 0]) : hinted);
    const b = times(cross(way, a), out);
    const bentBy = (angle: number): Directions => {
      const e = plus(
        times(way, along),
        plus(times(a, aside * Math.cos(angle)), times(b, aside * Math.sin(angle)))
      );
      return [unit(e), unit(minus(times(way, far), e))];
    };
    const cost = (angle: number) =>
      30 * Math.max(depth(torso, things, bentBy(angle)), 0) +
      0.05 * Math.abs(angle - swivel) +
      0.03 * Math.abs(angle);
    let best = swivel,
      least_ = cost(swivel) - 1e-4;
    for (let i = -6; i <= 6; i += 1) {
      const angle = (i / 6) * 2.6,
        price = cost(angle);
      if (price < least_) {
        best = angle;
        least_ = price - 1e-4;
      }
    }
    swivel += (best - swivel) * (1 - Math.exp(-dt * 14));
    return bentBy(swivel);
  };

  /** From hanging to what is asked, as far as there is room. */
  const roomFor = (
    torso: Frame,
    asked: Directions,
    things: readonly Around[],
    slack: number
  ): number => {
    if (depth(torso, things, asked) <= slack) return 1;
    const at = (t: number) => depth(torso, things, between(hanging, asked, t));
    // back from what is asked, to the first place that is free
    let best = 0,
      least = ANYTHING;
    for (let i = 11; i >= 0; i -= 1) {
      const d = at(i / 12);
      if (d <= slack) return edgeOf(at, i / 12, slack);
      if (d < least - 1e-4) {
        least = d;
        best = i / 12;
      }
    }
    return best;
  };

  return {
    /** How free each part is at rest: the model itself may touch, and is never pushed for it. */
    learn(things: readonly Around[]) {
      room = balls(hanging).map(([p]) => Math.max(clearance(things, p), 0.01));
    },
    /**
     * How high it may be raised beside a head that leans and turns, measured once: an arm eases
     * into that limit instead of knocking on it.
     */
    measure(volume: Volume, neck: Vector | null) {
      const highest = (tilt: number, yaw: number) => {
        const frame = neck ? pinned(after(leaning(tilt), spinning(yaw)), neck, neck) : AT_REST;
        const things: Around[] = [{ volume, frame, head: neck !== null }];
        const free = (raise: number) =>
          depth(AT_REST, things, [
            turned(leaning(-out * raise), hanging[0]),
            turned(leaning(-out * raise), hanging[1]),
          ]) <= 0.002;
        let top = 0;
        while (top < 160 && free(top + 4)) top += 4;
        return top;
      };
      caps = TILTS.map(tilt =>
        Array.from({ length: YAWS }, (_, i) => highest(tilt, (i * 360) / YAWS))
      );
    },
    /** How high it may be raised beside a head that stands like this. */
    cap(tilt: number, yaw: number): number {
      const table = caps;
      if (!table) return UNBOUND;
      const a = Math.min(
        Math.max((tilt - TILTS[0]) / (TILTS[1] - TILTS[0]), 0),
        TILTS.length - 1.001
      );
      const b = ((((yaw / 360) * YAWS) % YAWS) + YAWS) % YAWS;
      const i = Math.floor(a),
        j = Math.floor(b) % YAWS;
      const u = a - i,
        v = b - Math.floor(b),
        next = (j + 1) % YAWS;
      const row = (k: number) => table[k][j] * (1 - v) + table[k][next] * v;
      return row(i) * (1 - u) + row(i + 1) * u;
    },
    reset() {
      gave = 1;
      swivel = 0;
    },
    /** Where the arm goes: everything is said in the frame of the trunk it hangs from, but the
     * place it aims at, which is in the room. */
    solve(
      torso: Frame,
      ask: ArmAsk,
      grip: Grip | null,
      things: readonly Around[],
      dt: number
    ): ArmPose {
      let wanted = posed(ask),
        slack: number = SLACK.posed;
      if (grip && grip.hold > 0.001) {
        const goal = goalOf(torso, wanted, grip, things);
        const reached = aimed(torso, goal, things, dt);
        wanted = between(wanted, reached, smooth(grip.hold / 0.12));
        slack = SLACK.aiming;
      }
      const free = roomFor(torso, wanted, things, slack);
      // it makes room at once, and takes its place back without a jerk
      gave = free < gave ? free : Math.min(free, gave + dt * 7);
      const got = gave < 1 ? between(hanging, wanted, gave) : wanted;
      const bent = seen(torso, plus(shoulder, times(got[0], upper)));
      const upperFrame = pinned(
        after(torso.turn, arcTo(hanging[0], got[0])),
        shoulder,
        seen(torso, shoulder)
      );
      const lowerFrame = pinned(after(torso.turn, arcTo(hanging[1], got[1])), elbow, bent);
      const handFrame = ask.wrist
        ? pinned(after(lowerFrame.turn, leaning(-out * ask.wrist)), wrist, seen(lowerFrame, wrist))
        : lowerFrame;
      return {
        upper: upperFrame,
        lower: lowerFrame,
        hand: handFrame,
        elbow: bent,
        palm: seen(lowerFrame, blend(elbow, tip, build.palm)),
        tip: seen(handFrame, tip),
        free: gave,
        lost: gave < 1 ? Math.max(apart(wanted[0], got[0]), apart(wanted[1], got[1])) : 0,
      };
    },
    /** Each ball of a posed arm, how big it is and how much of it the head may hide: what the
     * checks look at. */
    balls(pose: ArmPose): readonly Ball[] {
      const fore = minus(pose.palm, pose.elbow);
      const list: readonly Ball[] = [
        { at: pose.elbow, radius: sleeve, under: ANYTHING },
        { at: plus(pose.elbow, times(fore, 0.3)), radius: forearm, under: UNDER_HEAD[2] },
        { at: plus(pose.elbow, times(fore, 0.66)), radius: forearm, under: UNDER_HEAD[3] },
        { at: pose.palm, radius: hand, under: 0 },
      ];
      return list.map((one, i) => ({
        ...one,
        radius: Math.min(one.radius, room ? room[i + 1] : ANYTHING),
      }));
    },
  };
}
export type Arm = ReturnType<typeof createArm>;

/** A share of the way from one posture of the arm to another. */
const between = (from: Directions, to: Directions, t: number): Directions => [
  towards(from[0], to[0], t),
  towards(from[1], to[1], t),
];
const apart = (a: Vector, b: Vector) =>
  (Math.acos(Math.min(Math.max(dot(a, b), -1), 1)) * 180) / Math.PI;

/** The last share of the way that is still free, between one that is and one that is not. */
function edgeOf(depthAt: (t: number) => number, free: number, slack: number): number {
  let low = free,
    high = free + 1 / 12;
  for (let i = 0; i < 6; i += 1) {
    const middle = (low + high) / 2;
    if (depthAt(middle) <= slack) low = middle;
    else high = middle;
  }
  return low;
}
