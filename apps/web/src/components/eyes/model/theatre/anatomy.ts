/**
 * The card of one body. A scene never asks who plays it: it asks for a look, a lean, an object
 * held, and the card says what this body does of it. Everything here is read on the model
 * itself, so a new shape brings its own card.
 */
import { linearColour } from '../colour';
import type { FaceSpec } from '../faces';
import type { BodyHeader, BoneRecord, Geometry } from '../geometry-file';
import { createArm, type ArmBuild, type Around } from './arm';
import { MANNERS, type BodyName, type Manner } from './manners';
import { createPuppet, STANDING, type Build, type Legs } from './puppet';
import { AT_REST, seen, type Vector } from './space';
import { distance, hullOf, readVolumes, type Volume } from './volume';

/** The heights every scene knows: the belly, the mouth, the eyes, the brows, the top. */
export interface Marks {
  readonly belly: number;
  readonly mouth: number;
  readonly eyes: number;
  readonly brows: number;
  readonly top: number;
}

/** Orbit's ring, where it is at rest. */
export interface RingShape {
  readonly middle: Vector;
  readonly radius: number;
  /** Where it goes lowest, towards the viewer, for one unit of radius. */
  readonly down: number;
  readonly near: number;
}

export interface Anatomy extends Manner {
  readonly name: BodyName;
  readonly build: Build;
  readonly marks: Marks;
  /** How wide its face is against BIP's. */
  readonly face: number;
  /** The colour of its brows, as light. */
  readonly browInk: readonly [number, number, number];
  /** Half its width, how far its face comes towards the viewer, the middle of its height. */
  readonly half: number;
  readonly front: number;
  readonly middle: number;
  /** Half the width of its head just under its top: what a hat goes around. */
  readonly brim: number;
  /** How far it falls sideways before its head meets the floor, in degrees. */
  readonly fall: number;
  readonly ring: RingShape | null;
  /** Where what is light on it is fixed, and which way it stands: a leaf, a key, a tie. */
  readonly light: { readonly at: Vector; readonly along: Vector } | null;
}

const STEP = 0.02;
/** Walk from outside along one direction (one unit long), and stop on the skin: how far that
 * is, or `null` when nothing is there. */
export function skinAlong(
  volumes: readonly Volume[],
  from: Vector,
  way: Vector,
  far: number
): number | null {
  const on = (t: number) =>
    Math.min(
      ...volumes.map(v =>
        distance(v, [from[0] + way[0] * t, from[1] + way[1] * t, from[2] + way[2] * t])
      )
    );
  for (let t = 0; t < far;) {
    const d = on(t);
    if (d < 0.002) return t;
    t += Math.max(d * 0.9, STEP / 4);
  }
  return null;
}

/** How far the front of a body comes at one place of the picture: `null` beside it. */
export function frontAt(volumes: readonly Volume[], x: number, high: number): number | null {
  const reach = 1.6;
  const t = skinAlong(volumes, [x, -reach, high], [0, 1, 0], reach + 0.1);
  return t === null ? null : reach - t;
}

function widest(volumes: readonly Volume[], top: number): number {
  let half = 0;
  for (let high = 0.1; high < top; high += 0.05) {
    const t = skinAlong(volumes, [2, 0, high], [-1, 0, 0], 2);
    if (t !== null) half = Math.max(half, 2 - t);
  }
  return half;
}

/** The ring is a tube: its middle is where the distance to it is the smallest. */
function ringOf(volume: Volume, bone: BoneRecord): RingShape {
  const middle: Vector = [bone.rest[3], bone.rest[7], bone.rest[11]];
  let radius = 0,
    least = 9;
  for (let r = 0.6; r < 1.6; r += 0.005) {
    const d = distance(volume, [middle[0] + r, middle[1], middle[2]]);
    if (d < least) {
      least = d;
      radius = r;
    }
  }
  // the bone stands on the plane of the ring: its own axis says how the plane leans
  const up: Vector = [bone.rest[1], bone.rest[5], bone.rest[9]];
  return { middle, radius, down: Math.abs(up[1]), near: Math.abs(up[2]) };
}

const lightOf = ({ rest }: BoneRecord) => ({
  at: [rest[3], rest[7], rest[11]] as const,
  along: [rest[1], rest[5], rest[9]] as const,
});

/** A foot without knees needs room under the body to swing: what stands on feet has legs. */
function legsOf({ header }: Geometry<BodyHeader>, manner: Manner): Legs | null {
  const { hip, foot } = header.joints;
  if (manner.stands !== 'feet' || !hip || !foot || !header.sole) return null;
  const [half, front, back] = header.sole;
  return { hip, foot, sole: { half, front, back } };
}

export interface Body {
  readonly anatomy: Anatomy;
  readonly geometry: Geometry<BodyHeader>;
  readonly volumes: Readonly<Record<string, Volume>>;
  /** The parts that make its silhouette: its head, and its trunk when it is another part. */
  readonly trunk: readonly Volume[];
  readonly hull: Readonly<Record<'head' | 'body' | 'extra', readonly Vector[]>>;
  /** Points of the trunk that the head covers at rest, all around the neck. */
  readonly collar: readonly Vector[];
  readonly puppet: ReturnType<typeof createPuppet>;
  readonly shoulder: Vector | null;
  readonly arms: ReturnType<typeof armsOf>;
}

function armBuildOf({ header }: Geometry<BodyHeader>, manner: Manner): ArmBuild | null {
  const { shoulder, elbow, wrist, tip } = header.joints;
  if (!shoulder || !elbow || !wrist || !tip) return null;
  const { arm = 0.13, forearm = 0.13, hand = 0.13 } = header.girth;
  return { shoulder, elbow, wrist, tip, girth: [arm, forearm, hand], palm: manner.palm };
}

function armsOf(build: ArmBuild | null, things: readonly Around[], neck: Vector | null) {
  if (!build) return null;
  const arms = { l: createArm(build, 'l'), r: createArm(build, 'r') };
  const head = things.find(one => one.head) ?? things[0];
  for (const arm of [arms.l, arms.r]) {
    arm.learn(things);
    arm.measure(head.volume, neck);
  }
  return arms;
}

/** Down from inside the head to the skin of the trunk, all around the neck. */
function collarOf(
  neck: Vector | null,
  head: Volume,
  body: Volume | undefined,
  shares: Manner['collar']
) {
  if (!neck || !body) return [];
  const found: Vector[] = [],
    half = widest([body], neck[2] + 0.35);
  for (const share of shares)
    for (let i = 0; i < 16; i += 1) {
      const angle = (i / 16) * Math.PI * 2,
        radius = share * half;
      const from: Vector = [
        neck[0] + radius * Math.cos(angle),
        neck[1] + radius * 0.8 * Math.sin(angle),
        neck[2] + 0.35,
      ];
      const t = skinAlong([body], from, [0, 0, -1], 0.7);
      if (t === null) continue;
      const p: Vector = [from[0], from[1], from[2] - t];
      if (distance(head, p) < -0.01) found.push(p);
    }
  return found;
}

function marksOf(face: FaceSpec, top: number, shoulder: Vector | null, manner: Manner): Marks {
  const belly = manner.arms === 'limbs' && shoulder ? shoulder[2] * 0.9 : face.mouthZ * 0.62;
  return {
    belly,
    mouth: face.mouthZ,
    eyes: face.eyeZ,
    brows: face.eyeZ + face.browHeight,
    top,
  };
}

/** Light on a dark glass, ink on a skin or on a bright panel (`shaders/*-face.ts`). */
function browInkOf(face: FaceSpec): readonly [number, number, number] {
  if (face.kind === 'skin') return linearColour(face.browInk);
  return face.kind === 'glass' ? [0.38, 0.84, 0.98] : [0.0115, 0.0865, 0.16];
}

/** Half the distance between BIP's eyes: what every face is compared to. */
const BIP_EYE_X = 0.307;

/** How high the body stands, and the middle of its height, read on its trunk. */
function heightsOf(trunk: readonly Volume[]) {
  const down = skinAlong(trunk, [0, 0, 3], [0, 0, -1], 3),
    up = skinAlong(trunk, [0, 0, -0.3], [0, 0, 1], 3);
  const top = 3 - (down ?? 1);
  return { top, middle: (top + (up ?? 0.3) - 0.3) / 2 };
}

/** The points of each part that an arm or a thing may meet. */
function hullsOf(volumes: Readonly<Record<string, Volume>>): Body['hull'] {
  return {
    head: hullOf(volumes.head),
    body: volumes.body ? hullOf(volumes.body) : [],
    extra: volumes.extra ? hullOf(volumes.extra) : [],
  };
}

/** How far it leans before its head or its body meets the floor, in degrees. */
function fallOf(puppet: Body['puppet'], hull: Body['hull']): number {
  const lowest = (lean: number) => {
    const posture = puppet({ ...STANDING, lean });
    return Math.min(
      ...hull.head.map(p => seen(posture.head, p)[2]),
      ...hull.body.map(p => seen(posture.torso, p)[2])
    );
  };
  let fall = 20;
  while (fall < 88 && lowest(fall) >= 0) fall += 0.5;
  return fall;
}

/** What an arm goes around: every part but a ring, the head said to be one. */
function thingsAround(volumes: Readonly<Record<string, Volume>>, neck: Vector | null): Around[] {
  return Object.entries(volumes)
    .filter(([bone]) => bone !== 'extra')
    .map(([bone, volume]) => ({ volume, frame: AT_REST, head: bone === 'head' && neck !== null }));
}

interface Measured {
  readonly name: BodyName;
  readonly manner: Manner;
  readonly face: FaceSpec;
  readonly header: BodyHeader;
  readonly volumes: Readonly<Record<string, Volume>>;
  readonly trunk: readonly Volume[];
  readonly hull: Body['hull'];
  readonly puppet: Body['puppet'];
  readonly build: Build;
  readonly marks: Marks;
  readonly top: number;
  readonly middle: number;
}

/** The card of a body, from what was measured on it. */
function anatomyOf(made: Measured): Anatomy {
  const { manner, marks, trunk, top, volumes } = made;
  const floats = manner.stands === 'air';
  const extra = made.header.bones.find(bone => bone.name === 'extra');
  return {
    ...manner,
    name: made.name,
    build: made.build,
    marks,
    face: made.face.eyeX / BIP_EYE_X,
    browInk: browInkOf(made.face),
    half: widest(trunk, top),
    front: frontAt(trunk, 0, marks.eyes) ?? 0.6,
    middle: floats ? made.middle : marks.belly,
    brim: brimOf(volumes.head, top),
    fall: floats ? 78 : fallOf(made.puppet, made.hull),
    ring: volumes.extra && extra ? ringOf(volumes.extra, extra) : null,
    light: extra ? lightOf(extra) : null,
  };
}

/** Everything one body is made of, ready to be moved. */
export function readBodyOf(name: BodyName, geometry: Geometry<BodyHeader>, face: FaceSpec): Body {
  const manner: Manner = MANNERS[name],
    { header } = geometry;
  const volumes = readVolumes(geometry);
  const trunk = [volumes.head, ...(volumes.body ? [volumes.body] : [])];
  const neck = manner.neck ? (header.joints.neck ?? null) : null;
  const { top, middle } = heightsOf(trunk);
  const build: Build = {
    neck,
    legs: legsOf(geometry, manner),
    middle: [0, 0, manner.stands === 'air' ? middle : 0],
    give: manner.give,
  };
  const puppet = createPuppet(build);
  const hull = hullsOf(volumes);
  const armBuild = armBuildOf(geometry, manner);
  const shoulder = armBuild?.shoulder ?? null;
  const marks = marksOf(face, top, shoulder, manner);
  return {
    geometry,
    volumes,
    trunk,
    hull,
    puppet,
    collar: collarOf(neck, volumes.head, volumes.body, manner.collar),
    shoulder,
    arms: manner.arms === 'limbs' ? armsOf(armBuild, thingsAround(volumes, neck), neck) : null,
    anatomy: anatomyOf({
      name,
      manner,
      face,
      header,
      volumes,
      trunk,
      hull,
      puppet,
      build,
      marks,
      top,
      middle,
    }),
  };
}

function brimOf(head: Volume, top: number): number {
  const t = skinAlong([head], [2, 0, top - 0.14], [-1, 0, 0], 2);
  return t === null ? 0.46 : 2 - t;
}
