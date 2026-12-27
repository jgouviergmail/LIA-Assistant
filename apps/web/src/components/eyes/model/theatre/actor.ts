/**
 * One body, moved. The rig keeps the face and the breath; a scene and the person's hand add
 * numbers; the puppet and the arms carry them without ever stretching a part or opening a
 * joint; the answer is one matrix a bone, which is all the graphics card reads.
 */
import type { BodyMotionPose } from '../../body-motion-geometry';
import type { ChannelValues } from '../../rig/channels';
import { EM_PER_UNIT, seenSize } from '../framing';
import type { BoneRecord } from '../geometry-file';
import { identity, type Matrix } from '../matrix';
import { clamp, smooth, unit as share } from '../scene/curves';
import type { Body } from './anatomy';
import type { ArmPose, Around, Grip } from './arm';
import { eased } from './elastic';
import { createStride, createTrail, type Trail } from './inertia';
import { ALL_AROUND } from './manners';
import type { BodyNumber, Reading } from './numbers';
import {
  movedBy,
  onSide,
  outwards,
  rimOf,
  SIDES,
  STANDING,
  type HeadAsk,
  type LegAsk,
  type Posture,
  type Side,
} from './puppet';
import {
  after,
  around,
  bowing,
  halfway,
  leaning,
  pinned,
  plus,
  seen,
  turned,
  writeFrame,
  type Frame,
  type Turn,
  type Vector,
} from './space';

/** The companion's right side is the viewer's left. */
export const BONE_SIDE = { l: 'R', r: 'L' } as const satisfies Record<Side, string>;

export interface ActorMoment {
  /** The rig's frame, its face already played (`look.ts`). */
  readonly values: Readonly<ChannelValues>;
  /** What the rig does with the whole body, in em, downwards as on the page. */
  readonly travel: Readonly<BodyMotionPose>;
  /** Every number, whoever gives it, and whether a scene poses one itself. */
  readonly read: Reading;
  readonly poses: (name: BodyNumber) => boolean;
  /** Held in the air by a point at this height, or `null`. */
  readonly heldBy: number | null;
  /** Where the hands are wanted, once the trunk is placed: places of the room. */
  readonly grips: () => Readonly<Partial<Record<Side, Grip>>>;
  readonly dt: number;
}

/** Where it touches the ground: to the viewer's right, above it, and how wide its shade is. */
export interface Footing {
  readonly x: number;
  readonly high: number;
  readonly wide: number;
}
export interface Extent {
  readonly left: number;
  readonly right: number;
  readonly top: number;
}

/** It may reach its limit, never knock against it. */
export function easedInto(value: number, most: number): number {
  if (most >= ALL_AROUND || Math.abs(value) <= most * 0.7) return value;
  if (most <= 0) return 0;
  const past = (Math.abs(value) - most * 0.7) / (most * 0.3);
  return Math.sign(value) * (most * 0.7 + most * 0.3 * Math.tanh(past));
}

/** How a body is squashed now; `at` is where one of its points goes. */
interface Shape {
  readonly height: number;
  readonly grown: Vector;
  /** The height it swells from: its middle when it floats, the ground when it stands. */
  readonly base: number;
  readonly at: (p: Vector) => Vector;
}

/** A degree of the rig's own joints, in degrees of these: a bone does not tear as a drawing. */
const RIG = { arm: 3.2, wrist: 2.4, leg: 0.8, pitch: 15, yaw: 24, yawAlone: 17 } as const;
/** How much of what its head cannot do alone a body does with it. */
const YIELDS = {
  withNeck: { tilt: 0.9, nod: 0.8 },
  without: { tilt: 0.78, nod: 0.6 },
} as const;

export function createActor(body: Body) {
  const { anatomy, hull, puppet, arms, volumes, shoulder, geometry } = body;
  const { neck, soft, stands, build } = anatomy;
  const { bones } = geometry.header;
  const yields = neck ? YIELDS.withNeck : YIELDS.without;
  const afloat = stands === 'air';
  const packed: Matrix = new Float32Array(bones.length * 12);
  const slots = new Map(
    bones.map((bone, i) => [bone.name, packed.subarray(i * 12, i * 12 + 12)] as const)
  );
  const boneNamed = (name: string): BoneRecord | null =>
    bones.find(bone => bone.name === name) ?? null;
  const extra = boneNamed('extra'),
    ribbon = boneNamed('bow');
  const carriers = {
    torso: identity(),
    head: identity(),
    extra: identity(),
    hand: identity(),
  };
  const rims = build.legs ? { l: rimOf(build.legs, 'l', 12), r: rimOf(build.legs, 'r', 12) } : null;
  const trail = createTrail(),
    stride = createStride();

  let clock = 0,
    pressed = 0,
    sunk = 0,
    hanging = 0,
    by = 1;
  /** How much the rig still poses each part by itself: a scene that poses it takes it over. */
  const own = { raiseL: 1, raiseR: 1, head: 1 };
  const holds = { l: 0, r: 0 },
    lastGrip: Partial<Record<Side, Vector>> = {};
  let posture: Posture = puppet(STANDING),
    shown: Partial<Record<Side, ArmPose>> = {},
    footing: Footing = { x: 0, high: 0, wide: 1 };

  const write = (bone: string, frame: Frame, scale?: Vector) => {
    const out = slots.get(bone);
    if (out) writeFrame(out, frame, scale);
  };

  function shapeOf({ values, travel, read }: ActorMoment): Shape {
    const breath = values.mass - 1;
    const rig = Math.cbrt((travel.sy / travel.sx) ** 2);
    const gives = 1 - 0.1 * share(read('press')) - 0.04 * share(read('sink'));
    const height = clamp(read('sq') * rig * (soft ? (1 + breath * 1.2) * gives : 1), 0.3, 1.6);
    const big = read('big'),
      across = soft ? 1 / Math.sqrt(height) : 1;
    const grown: Vector = [
      across * big,
      across * (soft ? read('flat') : 1) * big,
      (soft ? height : 1) * big,
    ];
    const base = afloat ? build.middle[2] : 0;
    return {
      height,
      grown,
      base,
      at: p => [p[0] * grown[0], p[1] * grown[1], base + (p[2] - base) * grown[2]],
    };
  }

  /** What the rig and the scene want of the head, and what it does of it by itself. */
  function headOf({ values, read }: ActorMoment, follow: Trail): { wants: HeadAsk; own: HeadAsk } {
    const wants = {
      tilt: read('tilt') + follow.tilt + values.tilt * own.head + values.massX * 22,
      nod: read('nod') + follow.nod + values.headPitch * RIG.pitch,
      yaw: read('yaw') + values.headYaw * (neck ? RIG.yaw : RIG.yawAlone),
    };
    if (!neck) return { wants, own: STANDING.head };
    return {
      wants,
      own: {
        tilt: easedInto(wants.tilt, neck.tilt),
        nod: easedInto(wants.nod, neck.nod),
        yaw: easedInto(wants.yaw, neck.yaw),
      },
    };
  }

  function legOf({ values, read }: ActorMoment, side: Side): LegAsk {
    const R = side === 'r';
    const roll = (R ? values.legR + values.footR : values.legL + values.footL) * RIG.leg;
    return {
      pitch: read(R ? 'pitchR' : 'pitchL'),
      out: -outwards(side) * roll + read(R ? 'outR' : 'outL'),
      lift: Math.max(read(R ? 'liftR' : 'liftL'), 0),
    };
  }

  /** Where it stands: the scene's place, the rig's, and the little life of what floats. */
  const placeOf = ({ travel, read }: ActorMoment) => ({
    x: read('x') + travel.x / EM_PER_UNIT + Math.sin(clock * 110) * read('shake'),
    y:
      read('y') -
      travel.y / EM_PER_UNIT +
      (afloat ? Math.sin(clock * 2.1) * 0.03 - read('fall') * 0.24 : 0),
    z: read('z'),
  });

  /** A rigid body sinks on its legs and its neck, and never stands taller than itself. */
  function settle({ values, read, dt, heldBy }: ActorMoment, shape: Shape) {
    const low = 1 - shape.height;
    const breath = (values.mass - 1) * 16 - values.massY * 12;
    pressed = eased(pressed, soft ? 0 : share(read('press') + low / 0.2), 40, dt);
    sunk = eased(sunk, soft ? 0 : share(read('sink') + 0.22 - breath + low / 0.26), 40, dt);
    // the point it turns around goes from the hand to its middle, it does not jump there
    if (heldBy !== null) by = hanging > 0 ? eased(by, heldBy, 9, dt) : heldBy;
    hanging = eased(hanging, heldBy === null ? 0 : 1, 20, dt);
    if (hanging < 0.002) hanging = 0;
  }

  function pose(moment: ActorMoment, shape: Shape, follow: Trail): Posture {
    const { read, travel, dt } = moment;
    const { wants, own: alone } = headOf(moment, follow);
    const { x, y, z } = placeOf(moment);
    settle(moment, shape);
    const lean =
      read('lean') +
      read('sway') +
      travel.roll +
      (wants.tilt - alone.tilt) * yields.tilt +
      read('fall') * anatomy.fall;
    const spin = read('spin') + read('turn') + wants.yaw - alone.yaw;
    const planted = stands === 'feet' && y <= 0.03 && read('fall') <= 0.05 && hanging === 0;
    const step = stride.step({ x, z, spin }, dt, planted);
    // a turn around itself in the air is a turn around its middle, not around its feet
    const tumbling = smooth((Math.abs(travel.roll) - 20) / 20);
    const made = puppet({
      at: [x, -z, y + Math.abs(step) * 0.012],
      lean: lean + step * 5.5,
      bow: read('bow') + read('fold') + (wants.nod - alone.nod) * yields.nod,
      spin,
      press: pressed,
      sink: sunk,
      held: Math.max(hanging, tumbling),
      by: hanging > 0 ? by : anatomy.marks.top * 0.5,
      legs: { l: legOf(moment, 'l'), r: legOf(moment, 'r') },
      head: alone,
    });
    return raised(made, shape);
  }

  /** Nothing goes under the floor: what falls lies on it. */
  function raised(made: Posture, shape: Shape): Posture {
    let low = 0;
    for (const p of hull.head) low = Math.min(low, seen(made.head, neck ? p : shape.at(p))[2]);
    for (const p of hull.body) low = Math.min(low, seen(made.torso, p)[2]);
    for (const p of hull.extra) low = Math.min(low, seen(made.head, p)[2]);
    if (hanging > 0 && rims)
      for (const side of SIDES) {
        const foot = made.feet[side];
        if (foot) for (const p of rims[side]) low = Math.min(low, seen(foot, p)[2]);
      }
    return low < -0.003 ? movedBy(made, [0, 0, -low]) : made;
  }

  /** How what is light on it stands: a leaf bends, a key winds, a ring turns around it. */
  function extraTurn({ read }: ActorMoment, follow: Trail, bone: BoneRecord): Turn {
    const { wobble } = follow;
    if (anatomy.extra === 'winds')
      return around([bone.rest[1], bone.rest[5], bone.rest[9]], read('key') + clock * 26);
    if (anatomy.extra === 'orbits')
      return after(
        leaning(wobble * 16 + read('ringLean')),
        bowing(Math.sin(clock * 1.3) * 3 + read('ringBow') - posture.bowed * 0.8)
      );
    if (anatomy.extra === 'tied') return leaning(read('leaf'));
    return leaning(wobble * 22 + Math.sin(clock * 1.7) * 1.6 + read('leaf'));
  }

  function placeLight(moment: ActorMoment, shape: Shape, follow: Trail) {
    const { torso, head } = posture;
    const headOf_ = (bone: BoneRecord): Vector => [bone.rest[3], bone.rest[7], bone.rest[11]];
    const hung = (carrier: Frame, at: Vector, turn: Turn, up = 0) =>
      pinned(
        after(carrier.turn, turn),
        at,
        plus(seen(carrier, neck ? at : shape.at(at)), turned(carrier.turn, [0, 0, up]))
      );
    let frame = head;
    if (extra) {
      const carrier = anatomy.extra === 'tied' ? torso : head;
      frame = hung(
        carrier,
        headOf_(extra),
        extraTurn(moment, follow, extra),
        moment.read('ringHigh')
      );
      write('extra', frame, moment.read('bare') > 0.5 ? [0, 0, 0] : undefined);
    }
    writeFrame(carriers.extra, frame);
    if (ribbon) write('bow', hung(head, headOf_(ribbon), leaning(follow.wobble * 7)));
  }

  /** The trunk and the head: a soft body swells, a rigid one keeps its size. */
  function placeTrunk(shape: Shape) {
    const { torso, head } = posture;
    const size = neck ? undefined : shape.grown;
    const lifted = shape.base * (1 - shape.grown[2]);
    const swollen = (frame: Frame): Frame =>
      neck || !lifted
        ? frame
        : { turn: frame.turn, at: plus(frame.at, turned(frame.turn, [0, 0, lifted])) };
    writeFrame(carriers.torso, swollen(torso), size);
    writeFrame(carriers.head, swollen(head), size);
    write('root', torso);
    write('body', swollen(torso), size);
    write('head', swollen(head), size);
  }

  function placeLegs() {
    const { torso, feet } = posture;
    for (const side of SIDES) {
      const foot = feet[side];
      if (!foot || !build.legs) continue;
      write(`foot.${BONE_SIDE[side]}`, foot);
      // the ring of a hip shares the bend between the leg and the body
      const hip = onSide(build.legs.hip, side);
      write(`hip.${BONE_SIDE[side]}`, pinned(halfway(foot.turn, torso.turn), hip, seen(foot, hip)));
    }
  }

  /** Everything a limb, or a thing, must go around. */
  function obstacles(): Around[] {
    const out: Around[] = [{ volume: volumes.head, frame: posture.head, head: neck !== null }];
    if (volumes.body) out.push({ volume: volumes.body, frame: posture.torso });
    for (const side of SIDES) {
      const foot = posture.feet[side],
        volume = volumes[`foot.${BONE_SIDE[side]}`];
      if (foot && volume) out.push({ volume, frame: foot });
    }
    return out;
  }

  /** How high an arm is raised: by the scene, by what it trails behind, by the rig. */
  function raiseOf({ values, read, poses, dt }: ActorMoment, follow: Trail, side: Side): number {
    const name = side === 'r' ? 'raiseR' : 'raiseL';
    own[name] = eased(own[name], poses(name) ? 0 : 1, 9, dt);
    const rig = (side === 'r' ? -values.armR : values.armL) * RIG.arm * own[name];
    const wanted = read(name) + follow.raise[side] + rig;
    if (!arms || wanted <= 0) return Math.max(wanted, -5);
    return easedInto(wanted, arms[side].cap(posture.own.tilt, posture.own.yaw));
  }

  /** A hand keeps the place it aimed at while it lets go of it. */
  function gripOf(asked: Grip | undefined, side: Side, dt: number): Grip | null {
    if (asked && asked.hold > 0.001) {
      lastGrip[side] = asked.at;
      holds[side] = Math.min(asked.hold, 1);
    } else holds[side] = Math.max(holds[side] - dt * 6, 0);
    const at = lastGrip[side];
    return holds[side] > 0.001 && at ? { at, hold: holds[side] } : null;
  }

  function placeLimb(
    moment: ActorMoment,
    follow: Trail,
    side: Side,
    grip: Grip | undefined,
    things: readonly Around[]
  ) {
    if (!arms) return;
    const { values, read, dt } = moment,
      R = side === 'r';
    const wrist = (R ? -values.wristR : values.wristL) * RIG.wrist;
    const made = arms[side].solve(
      posture.torso,
      {
        raise: raiseOf(moment, follow, side),
        forward: read(R ? 'forwardR' : 'forwardL') + follow.forward,
        bend:
          read(R ? 'bendR' : 'bendL') + follow.bend[side] + wrist * own[R ? 'raiseR' : 'raiseL'],
        twist: read(R ? 'twistR' : 'twistL'),
        wrist: read(R ? 'wristR' : 'wristL'),
      },
      gripOf(grip, side, dt),
      things,
      dt
    );
    shown[side] = made;
    write(`arm.${BONE_SIDE[side]}`, made.upper);
    write(`forearm.${BONE_SIDE[side]}`, made.lower);
    write(`hand.${BONE_SIDE[side]}`, made.hand);
  }

  /** A bud has no elbow: it goes up a little, and forward. */
  function placeBud(
    moment: ActorMoment,
    follow: Trail,
    shape: Shape,
    side: Side,
    grip: Grip | undefined
  ) {
    if (!shoulder) return;
    const hold = grip?.hold ?? 0,
      root = onSide(shoulder, side);
    const up = clamp(raiseOf(moment, follow, side) * 0.42 + hold * 12, -24, 46);
    const forward = moment.read(side === 'r' ? 'forwardR' : 'forwardL') + follow.forward;
    const turn = after(
      posture.torso.turn,
      after(leaning(-outwards(side) * up), bowing(-clamp(forward * 0.3 + hold * 34, -20, 44)))
    );
    const frame = pinned(turn, root, seen(posture.torso, shape.at(root)));
    write(`arm.${BONE_SIDE[side]}`, frame);
    if (side === 'l') writeFrame(carriers.hand, frame);
  }

  function placeArms(moment: ActorMoment, follow: Trail, shape: Shape) {
    shown = {};
    const asked = moment.grips(),
      things = obstacles();
    for (const side of SIDES)
      if (anatomy.arms === 'limbs') placeLimb(moment, follow, side, asked[side], things);
      else if (anatomy.arms === 'buds') placeBud(moment, follow, shape, side, asked[side]);
    if (shown.l) writeFrame(carriers.hand, shown.l.hand);
  }

  function footingOf(moment: ActorMoment): Footing {
    const belly = seen(posture.torso, [0, 0, anatomy.middle]),
      face = seen(posture.head, [0, 0, anatomy.marks.eyes]);
    const high = placeOf(moment).y;
    return {
      x: (belly[0] + face[0]) / 2,
      high: afloat ? high + 0.35 : Math.max(high, 0),
      wide: (0.6 + 0.36 * anatomy.half) * (1 + Math.abs(belly[0] - face[0]) * 0.45),
    };
  }

  return {
    anatomy,
    body,
    /** Three rows of four numbers a bone, in the order of the file. */
    bones: packed,
    carriers,
    get posture() {
      return posture;
    },
    get arms(): Readonly<Partial<Record<Side, ArmPose>>> {
      return shown;
    },
    get footing() {
      return footing;
    },
    obstacles,
    /** Move to this instant, and write every bone. */
    step(moment: ActorMoment) {
      const { read, dt } = moment;
      clock += Math.min(dt, 1);
      own.head = eased(own.head, moment.poses('tilt') ? 0.25 : 1, 9, dt);
      const shape = shapeOf(moment);
      const { x, y } = placeOf(moment);
      const lean = read('lean') + read('sway') + moment.travel.roll;
      const bow = read('bow') + read('fold'),
        spin = read('spin') + read('turn');
      const follow = trail.step({ x, y, lean, bow, spin }, dt, 1 - share(read('stiff')));
      posture = pose(moment, shape, follow);
      placeTrunk(shape);
      placeLegs();
      placeLight(moment, shape, follow);
      placeArms(moment, follow, shape);
      footing = footingOf(moment);
    },
    /** How far it reaches on the picture, as the viewer sees it. */
    extent(): Extent {
      let left = 0,
        right = 0,
        top = 0;
      const reach = (p: Vector) => {
        const near = seenSize(p[1]);
        left = Math.min(left, p[0] * near);
        right = Math.max(right, p[0] * near);
        top = Math.max(top, p[2] * near);
      };
      for (const p of hull.head) reach(seen(posture.head, p));
      for (const p of hull.extra) reach(seen(posture.head, p));
      for (const side of SIDES) {
        const arm = shown[side];
        if (arm) reach(arm.tip);
      }
      return { left, right, top };
    },
    /** Back to its place, as if nothing had ever moved it. */
    reset() {
      trail.reset();
      stride.reset();
      pressed = sunk = hanging = 0;
      holds.l = holds.r = 0;
      own.raiseL = own.raiseR = own.head = 1;
      arms?.l.reset();
      arms?.r.reset();
    },
  };
}
export type Actor = ReturnType<typeof createActor>;
